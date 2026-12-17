#!/usr/bin/env python3
"""Build standalone Smartphone Companion Probe HTML (public/sonobody_phone_probe.html).

Inlines minified SBProtocol (from src/companion/protocol.ts) + jsQR + PeerJS +
soft-white (#d4dae0) anti-bloom 8.4x19.2 Dual-Marker ArUco SVG + top-ergonomic
controls deck + primary RelativeOrientationSensor ('screen', 60Hz) with
deviceorientation fallback + Chrome WebXR Local 6-DoF ARCore Mode A & Mode B +
RTT ping/pong clock sync + room/token scoping + stream stop on disconnect.

Usage:
  python3 scripts/build_phone_companion.py [extra_out.html]
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_ROLLDOWN = ROOT / "node_modules" / ".bin" / "rolldown"
ROLLDOWN_CMD = [str(LOCAL_ROLLDOWN)] if LOCAL_ROLLDOWN.is_file() else ["npx", "rolldown"]

with tempfile.TemporaryDirectory() as tmp:
    jsqr_min_path = Path(tmp) / "jsqr.min.js"
    subprocess.run(
        ROLLDOWN_CMD
        + [
            str(ROOT / "node_modules/jsqr/dist/jsQR.js"),
            "--format",
            "iife",
            "--name",
            "jsQR",
            "--minify",
            "-o",
            str(jsqr_min_path),
        ],
        cwd=ROOT,
        check=True,
    )
    jsqr_js = jsqr_min_path.read_text(encoding="utf-8").replace("</script", "<\\/script")

    protocol_min_path = Path(tmp) / "sb_protocol.min.js"
    subprocess.run(
        ROLLDOWN_CMD
        + [
            str(ROOT / "src/companion/protocol.ts"),
            "--format",
            "iife",
            "--name",
            "SBProtocol",
            "--minify",
            "-o",
            str(protocol_min_path),
        ],
        cwd=ROOT,
        check=True,
    )
    protocol_js = protocol_min_path.read_text(encoding="utf-8").replace("</script", "<\\/script")

peerjs_js = (ROOT / "node_modules/peerjs/dist/peerjs.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")

PAT_0 = [1, 0, 1, 1, 0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 1, 0]
PAT_1 = [0, 0, 1, 0, 1, 1, 0, 0, 0, 1, 1, 1, 1, 0, 0, 1]


def build_dual_marker_svg() -> str:
    parts = [
        '<svg id="ctrlMarkerCard" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8.4 19.2" shape-rendering="crispEdges">',
        '<rect width="8.4" height="19.2" rx="0.35" fill="#d4dae0"/>',
        '<rect x="1.2" y="1.2" width="6" height="6" fill="#000000"/>',
        '<rect x="1.2" y="12.2" width="6" height="6" fill="#000000"/>',
    ]
    for r in range(4):
        for c in range(4):
            if PAT_0[r * 4 + c] == 0:
                parts.append(f'<rect x="{2.2 + c:.1f}" y="{2.2 + r:.1f}" width="1" height="1" fill="#d4dae0"/>')
            if PAT_1[r * 4 + c] == 0:
                parts.append(f'<rect x="{2.2 + c:.1f}" y="{13.2 + r:.1f}" width="1" height="1" fill="#d4dae0"/>')
    parts.append("</svg>")
    return "".join(parts)


DUAL_MARKER_SVG = build_dual_marker_svg()

HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
  <meta name="description" content="SonoBody Whole-Body Ultrasound Transducer Companion with 60 Hz RelativeOrientationSensor, Soft-White Anti-Bloom Optical Beacon, Chrome WebXR 6-DoF ARCore Mode, Pre-Scan Positioning Guide, Screen Wake-Lock, and Touch-Lock Shield." />
  <link rel="icon" href="data:," />
  <title>SonoBody USG Transducer Probe</title>
  <style>
    :root {
      color-scheme: dark;
      --housing-deep: #0b1016;
      --housing-mid: #151e28;
      --housing-hi: #202c3a;
      --bezel-line: #2d3d4f;
      --marker-orange: #ff8a3d;
      --marker-orange-deep: #d95d12;
      --lens-cyan: #5ec2ff;
      --awake-green: #4ce896;
      --lock-amber: #ffbe4d;
      --soft-white: #d4dae0;
      --txt-main: #edf3f9;
      --txt-mute: #93a8bd;
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      background: var(--housing-deep); color: var(--txt-main);
      font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      touch-action: manipulation; user-select: none; -webkit-user-select: none;
    }

    /* Sculpted Physical Ultrasound Probe Shell — Flipped Top-Controls / Bottom-Flush Beacon */
    .probe-shell {
      position: fixed; inset: 0;
      display: flex; flex-direction: column;
      background: radial-gradient(120% 60% at 50% 42%, #1d2836 0%, #111821 62%, #0a0e14 100%);
    }
    .probe-shell.xr-active {
      background: transparent;
    }
    .probe-shell.xr-active .probe-collar,
    .probe-shell.xr-active .ctrl-deck,
    .probe-shell.xr-active .probe-orient-strip,
    .probe-shell.xr-active .probe-footprint {
      background: rgba(11, 16, 22, 0.88);
      backdrop-filter: blur(8px);
    }
    .probe-shell.xr-active .probe-window {
      background: rgba(8, 12, 17, 0.14);
      border-color: rgba(94, 194, 255, 0.45);
      box-shadow: none;
    }
    .probe-shell.bright-boost .probe-beacon-card {
      box-shadow: 0 0 0 2px #0b1016, 0 0 0 3.5px #d4dae0, 0 6px 20px rgba(0, 0, 0, 0.75);
    }

    /* 1. Compact Top Status Collar (thumb-accessible) */
    .probe-collar {
      flex: 0 0 auto;
      background: linear-gradient(180deg, #0b1017 0%, #141d27 100%);
      border-bottom: 1px solid var(--bezel-line);
      padding: calc(3px + env(safe-area-inset-top, 0px)) 8px 5px;
      display: flex; flex-direction: column; gap: 4px;
      z-index: 5;
    }
    .collar-bar {
      display: flex; align-items: center; justify-content: space-between; gap: 4px; min-width: 0;
    }
    .probe-model-title {
      margin: 0; font-size: 11.5px; font-weight: 800; letter-spacing: 0.02em; color: #e5effa;
      white-space: nowrap; flex-shrink: 0;
    }
    .collar-pills {
      display: flex; align-items: center; gap: 4px; flex-wrap: nowrap; min-width: 0;
    }
    .ctrl-pill {
      padding: 4px 7px; border-radius: 999px; background: #19232f; color: #abc0d4;
      font: 700 10px/1.1 Inter, system-ui, sans-serif; border: 1px solid #2d3e52;
      cursor: pointer; white-space: nowrap; max-width: 118px; overflow: hidden; text-overflow: ellipsis;
    }
    .ctrl-pill.ok { background: #0e3622; border-color: #278052; color: #69f2a8; }
    .ctrl-pill.warn { background: #3b2710; border-color: #966223; color: #ffd089; }
    .awake-pill {
      padding: 4px 7px; border-radius: 999px; background: #16241e; border: 1px solid #264d3b;
      color: #82dcb0; font: 700 10px/1.1 Inter, system-ui, sans-serif; cursor: pointer; white-space: nowrap; flex-shrink: 0;
    }
    .awake-pill.on { background: #0f3824; border-color: #2c8f5c; color: #6bf5ab; }
    .collar-lock-btn {
      padding: 4px 7px; border-radius: 999px; background: #2b2112; border: 1px solid #7d5923;
      color: #ffd07a; font: 700 10px/1.1 Inter, system-ui, sans-serif; cursor: pointer; white-space: nowrap; flex-shrink: 0;
    }

    .pair-controls { display: grid; grid-template-columns: 1.15fr 0.85fr auto auto; gap: 5px; align-items: center; }
    .pair-controls[hidden] { display: none !important; }
    .scan-btn {
      padding: 7px 8px; border-radius: 8px; border: 1px solid var(--marker-orange);
      background: var(--marker-orange); color: #1b0d02; font: 800 11px/1.1 Inter, system-ui, sans-serif; cursor: pointer;
    }
    .room-inp {
      width: 100%; padding: 6px; border-radius: 8px; border: 1px solid #314459;
      background: #090e14; color: #ffffff; font: 800 11.5px/1.1 monospace;
      text-transform: uppercase; letter-spacing: 0.12em; text-align: center;
    }
    .link-btn {
      padding: 7px 10px; border-radius: 8px; border: 1px solid #3c82ba;
      background: #18354d; color: #c4e6ff; font: 700 11px/1.1 Inter, system-ui, sans-serif; cursor: pointer;
    }
    .disc-btn {
      padding: 7px 8px; border-radius: 8px; border: 1px solid #8a3a3a;
      background: #3d1818; color: #ffd4d4; font: 700 11px/1.1 Inter, system-ui, sans-serif; cursor: pointer;
    }
    .disc-btn[hidden] { display: none !important; }
    .pair-note { font-size: 9.5px; color: #91a8bf; line-height: 1.28; }
    .pair-note[hidden] { display: none !important; }

    /* 2. Sculpted Transducer Body with Lateral Marker Notch & Medial Grip Ribs */
    .probe-body {
      flex: 1 1 auto; min-height: 0;
      display: flex; flex-direction: row;
      position: relative; overflow: hidden;
    }
    .probe-shell.body-grip .probe-body { flex-direction: row-reverse; }

    .probe-marker-rail {
      width: 24px; flex-shrink: 0;
      background: linear-gradient(180deg, #2a190d 0%, #3d210d 35%, #e86c1a 50%, #ff9447 72%, #d95d12 100%);
      border-right: 1px solid rgba(255, 174, 112, 0.45);
      display: flex; flex-direction: column; align-items: center; justify-content: space-between;
      padding: 10px 0; position: relative;
      box-shadow: inset -2px 0 6px rgba(0, 0, 0, 0.45);
    }
    .probe-shell.body-grip .probe-marker-rail {
      border-right: 0;
      border-left: 1px solid rgba(255, 174, 112, 0.5);
      box-shadow: inset 2px 0 6px rgba(0, 0, 0, 0.45);
    }
    .marker-led {
      width: 10px; height: 10px; border-radius: 50%;
      background: #ffb378; border: 2px solid #231003;
      box-shadow: 0 0 10px #ff8a3d;
    }
    .marker-rail-text {
      writing-mode: vertical-rl; transform: rotate(180deg);
      font: 900 10px/1 Inter, system-ui, sans-serif;
      letter-spacing: 0.14em; color: #fff5ec;
      text-shadow: 0 1px 2px rgba(0, 0, 0, 0.75);
      white-space: nowrap;
    }
    .probe-shell.body-grip .marker-rail-text { transform: none; }
    .marker-notch-bump {
      width: 15px; height: 30px; border-radius: 8px;
      background: linear-gradient(180deg, #ffd2ad 0%, #ff8a3d 45%, #9e3d04 100%);
      border: 1.5px solid #2b1202;
      box-shadow: 0 2px 6px rgba(0, 0, 0, 0.6);
    }

    .probe-grip-rail {
      width: 14px; flex-shrink: 0;
      background: linear-gradient(180deg, #10161e 0%, #18212c 50%, #10161e 100%);
      border-left: 1px solid #233040;
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 7px;
      padding: 10px 0;
    }
    .probe-shell.body-grip .probe-grip-rail {
      border-left: 0; border-right: 1px solid #233040;
    }
    .grip-rib {
      width: 8px; height: 13px; border-radius: 4px;
      background: linear-gradient(180deg, #273545 0%, #0e141c 100%);
      border: 1px solid #314255;
    }

    /* Center Probe Face: Top .ctrl-deck + Bottom-Flush #markerStage */
    .probe-face {
      flex: 1 1 auto; min-width: 0; min-height: 0;
      display: flex; flex-direction: column;
      padding: 4px 6px 0 6px; gap: 4px;
    }

    /* TOP Membrane Controls Deck (thumb naturally grips upper half) */
    .ctrl-deck {
      flex: 0 0 auto;
      display: flex; flex-direction: column; gap: 4px;
      padding: 2px; border-radius: 10px;
      transition: opacity 0.18s ease;
      z-index: 4;
    }
    .probe-shell.is-locked .ctrl-deck {
      opacity: 0.25;
      filter: saturate(0.5);
    }
    .probe-inclinometer {
      flex: 0 0 auto;
      display: flex; align-items: center; justify-content: space-between; gap: 6px;
      padding: 3px 8px; border-radius: 7px;
      background: #0d131b; border: 1px solid #253445;
      font-size: 10px;
    }
    .ctrl-room { color: #9ab0c5; font-weight: 700; white-space: nowrap; }
    .ctrl-room b { color: #ffffff; font-family: monospace; letter-spacing: 0.08em; }
    .ctrl-angles { font-family: monospace; font-weight: 700; color: #7ec8ff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    .ctrl-thumb-row {
      display: grid; grid-template-columns: 1fr 1.15fr 0.92fr; gap: 5px;
    }
    .ctrl-big {
      padding: 8px 5px; border-radius: 9px; border: 1px solid #324559; background: #192431;
      color: #edf4fc; display: flex; flex-direction: column; align-items: center; justify-content: center;
      gap: 1px; cursor: pointer; text-align: center;
      box-shadow: 0 2px 0 rgba(0, 0, 0, 0.45);
    }
    .ctrl-big b { font-size: 11.5px; line-height: 1.15; }
    .ctrl-big small { font-size: 9px; color: #9db3c8; line-height: 1.1; }
    .ctrl-big.tare { background: #152b3e; border-color: #3872a3; }
    .ctrl-big.tare.flash { background: #49b6ff; color: #08131c; }
    .ctrl-big.clutch { background: #281c12; border-color: #825027; }
    .ctrl-big.clutch.held { background: var(--marker-orange); border-color: var(--marker-orange); color: #1a0c02; }
    .ctrl-big.clutch.held small { color: #361c05; }
    .ctrl-big.lock-key { background: #292112; border-color: #8f6724; color: #ffe2a4; }
    .ctrl-big.lock-key small { color: #d8b774; }
    .ctrl-big.lock-key.ready-pulse { border-color: #ffbe4d; box-shadow: 0 0 0 1px rgba(255, 190, 77, 0.35); }

    .ctrl-btn-row { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 4px; }
    .ctrl-btn {
      padding: 7px 2px; border-radius: 7px; border: 1px solid #2d3d4f; background: #16202b;
      color: #dbe7f3; font: 700 10px/1.1 Inter, system-ui, sans-serif; cursor: pointer;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .ctrl-btn.acc { background: #17334b; border-color: #3a80b8; color: #c2e5ff; }
    .ctrl-btn.active { background: var(--marker-orange); border-color: var(--marker-orange); color: #190d03; }
    .ctrl-btn.xr-on { background: #0f4438; border-color: #3ef095; color: #b7ffdf; }

    /* WebXR ARCore 6-DoF Bar inside .ctrl-deck */
    .ar-hud-panel {
      display: flex; flex-direction: column; gap: 4px;
      padding: 6px; border-radius: 9px;
      background: rgba(11, 27, 36, 0.92); border: 1px solid #3576a8;
    }
    .ar-hud-panel[hidden] { display: none !important; }
    .ar-pos-guide {
      padding: 4px 7px; border-radius: 6px;
      background: rgba(20, 30, 42, 0.92); border: 1px solid #35506b;
      color: #cfe6fc; font-size: 10px; line-height: 1.3; margin-bottom: 2px;
    }
    .ar-pos-guide.warn {
      background: rgba(58, 34, 12, 0.94); border-color: #b8732a; color: #ffe1b5;
    }
    .ar-hud-status {
      font: 700 10px/1.25 monospace; color: #9de2ff;
    }
    .ar-hud-btns {
      display: grid; grid-template-columns: 1.35fr 0.82fr 0.78fr 0.52fr; gap: 4px;
    }
    .ar-hud-btn {
      padding: 6px 6px; border-radius: 7px; border: 1px solid #3d7fb5;
      background: #173750; color: #dff2ff; font: 700 10.5px/1.1 Inter, system-ui, sans-serif; cursor: pointer;
    }
    .ar-hud-btn.prim { background: #ff8a3d; border-color: #ff8a3d; color: #1a0c02; }
    .ar-hud-btn.done { background: #0e3a25; border-color: #3ef095; color: #8dffca; }

    .probe-orient-strip {
      flex: 0 0 auto;
      display: flex; align-items: center; justify-content: space-between;
      padding: 2px 7px; border-radius: 6px;
      background: rgba(13, 19, 27, 0.86); border: 1px solid #263546;
      font-size: 9px; font-weight: 800; letter-spacing: 0.07em;
    }
    .probe-shell.body-grip .probe-orient-strip { flex-direction: row; }
    .probe-shell:not(.body-grip) .probe-orient-strip { flex-direction: row-reverse; }
    .orient-med { color: #8ba3bc; }
    .orient-lat { color: #ff9d5c; display: inline-flex; align-items: center; gap: 4px; }

    /* Bottom-Flush Anti-Bloom Optical Beacon Window (~6mm from charging-port edge) */
    .probe-window {
      flex: 1 1 auto; min-height: 0;
      background: #080c11;
      border: 1.5px solid #233242; border-bottom: 0;
      border-radius: 14px 14px 0 0;
      padding: 5px 5px 0 5px;
      display: flex; align-items: flex-end; justify-content: center;
      position: relative; overflow: hidden;
    }
    .probe-beacon-card {
      height: 100%; max-height: 100%; max-width: 100%;
      aspect-ratio: 8.4 / 19.2;
      background: #d4dae0;
      border: 2.5px solid #0b1016;
      border-bottom-width: 1px;
      border-radius: 7px 7px 2px 2px;
      padding: 2px 2px 1px 2px;
      display: flex; align-items: flex-end; justify-content: center;
      align-self: flex-end; margin: 0;
    }
    .probe-beacon-card[hidden] { display: none !important; }
    .probe-beacon-card svg {
      width: 100%; height: 100%; display: block;
    }

    /* Live WebXR Reticle inside Camera Passthrough Window */
    .xr-window-reticle {
      position: absolute; inset: 10px;
      border: 1.5px dashed rgba(94, 194, 255, 0.55); border-radius: 12px;
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
      pointer-events: none; text-align: center; padding: 10px;
    }
    .xr-window-reticle[hidden] { display: none !important; }
    .xr-reticle-badge {
      padding: 4px 10px; border-radius: 999px;
      background: rgba(11, 16, 22, 0.85); border: 1px solid #5ec2ff;
      color: #c9ecff; font: 800 10.5px/1.2 monospace;
    }

    /* Touch Gimbal Fallback inside Probe Window */
    .touch-pad {
      width: 100%; height: 100%;
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      position: relative; touch-action: none;
    }
    .touch-pad[hidden] { display: none !important; }
    .tp-grid {
      width: min(56vw, 200px); height: min(56vw, 200px); border-radius: 50%;
      border: 1.5px dashed #3d5b7a; position: relative;
      display: flex; align-items: center; justify-content: center;
      background: radial-gradient(circle, #182738 0%, #0d141d 100%);
    }
    .tp-grid::before, .tp-grid::after {
      content: ""; position: absolute; background: rgba(125, 175, 225, 0.22);
    }
    .tp-grid::before { width: 100%; height: 1px; }
    .tp-grid::after { width: 1px; height: 100%; }
    .tp-puck {
      width: 34px; height: 34px; border-radius: 50%; background: var(--marker-orange);
      box-shadow: 0 0 14px rgba(255, 138, 61, 0.65); border: 2px solid #fff3e8;
      position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%);
      pointer-events: none;
    }
    .tp-caption { margin-top: 6px; font-size: 10px; color: #9ab2c9; text-align: center; line-height: 1.25; }

    /* 3. Ultra-Slim Bottom Acoustic Contact Micro-Lip (~2mm so ID 1 sits ~6mm from physical skin edge) */
    .probe-footprint {
      flex: 0 0 auto;
      background: linear-gradient(180deg, #162230 0%, #274764 100%);
      border-top: 1.5px solid #4d88b8;
      padding: 1px 6px calc(1px + env(safe-area-inset-bottom, 0px));
      display: flex; align-items: center; justify-content: center;
      z-index: 5;
    }
    .footprint-title {
      font: 900 9px/1.15 Inter, system-ui, sans-serif;
      letter-spacing: 0.06em; color: #d6eeff; text-align: center; white-space: nowrap;
    }

    /* 4. Top-Zone Accidental-Touch Lock Shield (1.2s Hold to Unlock — leaves bottom markers 100% clear) */
    .touch-lock-shield {
      position: fixed; top: 0; left: 0; right: 0; height: 156px; z-index: 45;
      touch-action: none;
      display: flex; flex-direction: column; align-items: center; justify-content: flex-start; gap: 7px;
      padding: calc(10px + env(safe-area-inset-top, 0px)) 12px 10px;
      background: linear-gradient(180deg, rgba(10, 14, 20, 0.96) 0%, rgba(10, 14, 20, 0.88) 82%, rgba(10, 14, 20, 0.0) 100%);
    }
    .touch-lock-shield[hidden] { display: none !important; }
    .unlock-pill {
      position: relative; overflow: hidden;
      display: flex; align-items: center; gap: 9px;
      padding: 10px 18px; border-radius: 999px;
      background: rgba(20, 27, 36, 0.98);
      border: 1.5px solid var(--lock-amber);
      color: #ffe3a8; font: 800 12px/1.1 Inter, system-ui, sans-serif;
      box-shadow: 0 6px 20px rgba(0, 0, 0, 0.75);
      cursor: pointer; touch-action: none;
    }
    .unlock-fill {
      position: absolute; left: 0; top: 0; bottom: 0; width: 0%;
      background: rgba(255, 190, 77, 0.36);
      pointer-events: none;
      transition: width 0.04s linear;
    }
    .unlock-pill span { position: relative; z-index: 1; }
    .lock-footer-badge {
      padding: 5px 12px; border-radius: 999px;
      background: rgba(11, 17, 24, 0.94); border: 1px solid #445a72;
      color: #c2d7ec; font: 700 10px/1.2 Inter, system-ui, sans-serif;
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.65);
      pointer-events: none; white-space: nowrap;
    }

    /* Toast notification */
    .probe-toast {
      position: fixed; left: 50%; top: 56px; transform: translateX(-50%);
      z-index: 60; padding: 7px 14px; border-radius: 999px;
      background: rgba(13, 24, 34, 0.95); border: 1px solid #3c78a8;
      color: #d8eeff; font: 700 11px/1.2 Inter, system-ui, sans-serif;
      box-shadow: 0 6px 18px rgba(0, 0, 0, 0.6); pointer-events: none;
      white-space: nowrap;
    }
    .probe-toast[hidden] { display: none !important; }

    /* Camera QR & Printable Waistband Tag Modals */
    .qr-modal {
      position: fixed; inset: 0; z-index: 70; background: rgba(7, 11, 16, 0.95);
      display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 16px; gap: 12px;
    }
    .qr-modal[hidden] { display: none !important; }
    .qr-viewbox {
      width: min(86vw, 330px); height: min(86vw, 330px); border-radius: 16px; overflow: hidden;
      border: 2px solid var(--marker-orange); position: relative; background: #000;
    }
    .qr-viewbox video { width: 100%; height: 100%; object-fit: cover; display: block; }
    .qr-reticle {
      position: absolute; inset: 20%; border: 2.5px dashed rgba(103, 240, 166, 0.9);
      border-radius: 12px; pointer-events: none;
      box-shadow: 0 0 0 999px rgba(0, 0, 0, 0.26);
    }
    .qr-status { font-size: 12px; color: #d0e0ef; text-align: center; max-width: 320px; line-height: 1.38; }
    .qr-actions { display: flex; flex-wrap: wrap; gap: 10px; justify-content: center; }
    .qr-photo-btn {
      padding: 10px 14px; border-radius: 9px; border: 1px solid #3a80b8;
      background: #18344c; color: #bfe4ff; font: 700 13px/1 Inter, system-ui, sans-serif; cursor: pointer;
    }
    .qr-close {
      padding: 10px 20px; border-radius: 9px; border: 1px solid #3c4f63;
      background: #1b2632; color: #fff; font: 600 13px/1 Inter, system-ui, sans-serif; cursor: pointer;
    }
    .tag-preview-card {
      background: #ffffff; color: #111820; border-radius: 12px; padding: 14px; text-align: center;
      display: flex; flex-direction: column; align-items: center; gap: 8px; max-width: 320px;
    }
    .tag-preview-card img, .tag-preview-card canvas {
      width: 35mm; height: 35mm; border: 1px solid #334; display: block;
    }
  </style>
</head>
<body>
  <div id="ctrlShell" class="probe-shell body-grip">
    <!-- Top Status Collar (always reachable at top edge) -->
    <header class="probe-collar">
      <div class="collar-bar">
        <h1 class="probe-model-title">🩺 USG Probe</h1>
        <div class="collar-pills">
          <button id="awakeBtn" type="button" class="awake-pill" title="Keep screen awake & boost optical contrast">☀ Awake</button>
          <button id="ctrlLinkBadge" type="button" class="ctrl-pill" title="Tap to show/hide laptop pairing">Link: Pair ▾</button>
          <button id="topLockBtn" type="button" class="collar-lock-btn" title="Lock controls against accidental touch">🔒</button>
        </div>
      </div>
      <div id="pairControls" class="pair-controls">
        <button id="scanQrBtn" type="button" class="scan-btn">📷 Scan Laptop QR</button>
        <input id="roomInput" class="room-inp" type="text" maxlength="64" placeholder="ROOM CODE" aria-label="Laptop Room Code" />
        <button id="linkRoomBtn" type="button" class="link-btn">🔗 Link</button>
        <button id="disconnectBtn" type="button" class="disc-btn" hidden>⏹ Stop</button>
      </div>
      <div id="pairNote" class="pair-note">On laptop (<b>Phone &amp; Vision</b> tab), click QR to enlarge, then tap <b>📷 Scan Laptop QR</b> or enter the 4-letter Room Code.</div>
    </header>

    <!-- Sculpted Transducer Housing -->
    <div class="probe-body">
      <aside class="probe-marker-rail" aria-label="Physical lateral probe orientation marker ridge">
        <span class="marker-led" aria-hidden="true"></span>
        <span class="marker-rail-text">● MARKER · LATERAL</span>
        <span class="marker-notch-bump" title="Physical Transducer Orientation Notch (Lateral)" aria-hidden="true"></span>
      </aside>

      <!-- Flipped Ergonomic Face: Thumb Controls Deck on TOP -> Soft-White Markers Flush at BOTTOM -->
      <main class="probe-face">
        <section id="ctrlDeck" class="ctrl-deck" aria-label="Transducer membrane controls">
          <div class="probe-inclinometer">
            <span class="ctrl-room">ROOM <b id="roomLabel">----</b></span>
            <span id="ctrlImuReadout" class="ctrl-angles">IMU Starting…</span>
          </div>

          <div class="ctrl-thumb-row">
            <button id="ctrlTareBtn" type="button" class="ctrl-big tare">
              <b>🎯 TARE</b>
              <small>Zero neutral</small>
            </button>
            <button id="ctrlClutchBtn" type="button" class="ctrl-big clutch">
              <b>✋ CLUTCH</b>
              <small>Hold to move</small>
            </button>
            <button id="ctrlLockBtn" type="button" class="ctrl-big lock-key">
              <b>🔒 LOCK</b>
              <small>Touch shield</small>
            </button>
          </div>

          <div class="ctrl-btn-row">
            <button id="ctrlGyroBtn" type="button" class="ctrl-btn acc">🧭 Gyro</button>
            <button id="ctrlFreezeBtn" type="button" class="ctrl-btn">❄ Freeze</button>
            <button id="ctrlGripBtn" type="button" class="ctrl-btn">🩺 Body</button>
            <button id="ctrlArBtn" type="button" class="ctrl-btn" title="Chrome WebXR Local 6-DoF ARCore Mode (VIO pose, depthSensing unavailable)">🚀 6-DoF AR</button>
            <button id="ctrlPadBtn" type="button" class="ctrl-btn">👆 Gimbal</button>
          </div>

          <div id="arHudPanel" class="ar-hud-panel" hidden>
            <div id="arPosGuide" class="ar-pos-guide warn">📋 Position First (ISB): Head Turned 30°–45° Contralaterally before Local 6-DoF ARCore calibration.</div>
            <div id="arStatusText" class="ar-hud-status">Local 6-DoF ARCore Ready (depthSensing: unavailable) · Press bottom edge to Sternal Notch (Tap 1)</div>
            <div class="ar-hud-btns">
              <button id="arCalBtn" type="button" class="ar-hud-btn prim">📍 Tap 1: Sternal Notch</button>
              <button id="arMarkerBtn" type="button" class="ar-hud-btn done" title="Keep #d4dae0 ArUco markers on front screen for simultaneous webcam + Local 6-DoF ARCore hybrid fusion">👁 Markers</button>
              <button id="arTagPrintBtn" type="button" class="ar-hud-btn">🏷 3.5cm Tag</button>
              <button id="arExitBtn" type="button" class="ar-hud-btn">✕ Exit</button>
            </div>
          </div>
        </section>

        <div class="probe-orient-strip">
          <span class="orient-med">◀ MEDIAL SIDE</span>
          <span class="orient-lat">ORANGE NOTCH = LATERAL ● ▶</span>
        </div>

        <div class="probe-window">
          <section id="markerStage" class="probe-beacon-card" aria-label="Anti-bloom optical tracking fiducial beacon">
            __DUAL_MARKER_SVG__
          </section>
          <div id="xrReticle" class="xr-window-reticle" hidden>
            <div id="xrReticleBadge" class="xr-reticle-badge">🚀 WebXR ARCore 6-DoF Streaming</div>
            <div id="xrReticleCoords" class="xr-reticle-badge">Tap 1 Sternal Notch → Tap 2 Right Acromion, or aim at 3.5cm Tag</div>
          </div>
          <section id="touchStage" class="touch-pad" hidden aria-label="Touch Tilt and Rotate Gimbal">
            <div id="tpGrid" class="tp-grid">
              <div id="tpPuck" class="tp-puck"></div>
            </div>
            <div class="tp-caption">Drag horizontally: <b>Rotate (±95°)</b> · Vertically: <b>Tilt (±42°)</b><br/><small>Double-tap pad to center 0°</small></div>
          </section>
        </div>
      </main>

      <aside class="probe-grip-rail" aria-hidden="true">
        <span class="grip-rib"></span>
        <span class="grip-rib"></span>
        <span class="grip-rib"></span>
        <span class="grip-rib"></span>
        <span class="grip-rib"></span>
      </aside>
    </div>

    <!-- Slim Bottom Charging-Port Contact Lip (keeps ID 1 within ~6mm of actual skin) -->
    <footer id="ctrlBodyBanner" class="probe-footprint" aria-label="Acoustic lens footprint contact edge">
      <div id="footprintTitle" class="footprint-title">▼ ACOUSTIC FOOTPRINT · PRESS EDGE ONTO RIGHT NECK / SHOULDER ▼</div>
    </footer>
  </div>

  <!-- Top-Zone Accidental-Touch Lock Shield (1.2s Hold to Unlock) -->
  <div id="touchLockShield" class="touch-lock-shield" hidden>
    <button id="unlockHoldBtn" type="button" class="unlock-pill">
      <div id="unlockFill" class="unlock-fill"></div>
      <span id="unlockLabel">🔒 TOUCH LOCKED · Hold 1.2s to Unlock</span>
    </button>
    <div class="lock-footer-badge">🔒 Top Keypad Locked · Bottom Markers Clear</div>
  </div>

  <div id="probeToast" class="probe-toast" hidden></div>

  <!-- Rear-Camera QR Scanner Modal -->
  <div id="qrModal" class="qr-modal" hidden>
    <div class="qr-viewbox">
      <video id="qrVideo" playsinline muted autoplay></video>
      <div class="qr-reticle"></div>
    </div>
    <div id="qrStatus" class="qr-status">Center the computer's QR code inside the green box (tip: click the QR on your computer to enlarge it)…</div>
    <input id="qrFileInp" type="file" accept="image/*" capture="environment" hidden />
    <div class="qr-actions">
      <button id="qrPhotoBtn" type="button" class="qr-photo-btn">📸 Snap QR Photo</button>
      <button id="qrCloseBtn" type="button" class="qr-close">✕ Cancel</button>
    </div>
  </div>

  <!-- Printable 3.5cm Waistband AR Tag Modal (Mode B Moving Hips) -->
  <div id="arTagModal" class="qr-modal" hidden>
    <div class="tag-preview-card">
      <b>Mode B: 3.5 cm Pelvis Waistband Tag</b>
      <div id="arTagCanvasHost"></div>
      <small>Print at 100% scale (3.5 cm × 3.5 cm) and clip to your waistband ~4.5 cm above Right ASIS for moving-hip ARCore 6-DoF tracking.</small>
    </div>
    <div class="qr-actions">
      <button id="arTagCloseBtn" type="button" class="qr-close">✕ Close</button>
    </div>
  </div>

  <video id="noSleepVideo" playsinline muted loop style="position:fixed;width:1px;height:1px;opacity:0.001;pointer-events:none;left:-10px;top:-10px"></video>

  <script>__SB_PROTOCOL_MIN__</script>
  <script>__JSQR_MIN__</script>
  <script>__PEERJS_MIN__</script>
  <script>
  (function () {
    "use strict";

    var PROTO = window.SBProtocol || {};
    var PROTOCOL_VERSION = PROTO.COMPANION_PROTOCOL_VERSION || 4;

    function getParam(src, name) {
      try {
        var qs = new URLSearchParams(src);
        if (qs.has(name)) return qs.get(name);
      } catch (e) {}
      var m = String(src || "").match(new RegExp("[?#&]" + name + "=([^&#]+)"));
      return m ? decodeURIComponent(m[1]) : null;
    }

    function sanitizeRoom(rawRoom) {
      var cleaned = String(rawRoom || "").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 24).toUpperCase();
      return cleaned || "LINK";
    }

    function parsePairingPayload(raw) {
      var s = String(raw || "").trim();
      if (!s) return null;
      var rm = getParam(s, "room");
      var pr = getParam(s, "peer");
      var tk = getParam(s, "token");
      if (rm || pr) {
        var cleanRoom = sanitizeRoom(rm || (pr ? pr.replace(/^sp2-host-/i, "").slice(0, 8) : "LINK"));
        var cleanPeer = pr || ("sp2-host-" + cleanRoom.toLowerCase());
        return { room: cleanRoom, peer: cleanPeer, token: tk ? String(tk).trim() : "" };
      }
      var colonParts = s.split(":");
      if (colonParts.length === 2 && /^[A-Za-z0-9_-]{3,24}$/.test(colonParts[0]) && /^[A-Za-z0-9_=-]{4,96}$/.test(colonParts[1])) {
        var cRoom = sanitizeRoom(colonParts[0]);
        return { room: cRoom, peer: "sp2-host-" + cRoom.toLowerCase(), token: colonParts[1] };
      }
      if (/^[A-Za-z0-9_-]{3,24}$/.test(s)) {
        var code = sanitizeRoom(s);
        return { room: code, peer: "sp2-host-" + code.toLowerCase(), token: "" };
      }
      return null;
    }

    // Exact W3C DeviceOrientation ZXY quaternion matching THREE.Euler(beta, gamma, alpha, 'ZXY')
    function w3cEulerToQuat(alphaDeg, betaDeg, gammaDeg) {
      var d2r = Math.PI / 180;
      var x = (betaDeg || 0) * d2r * 0.5;
      var y = (gammaDeg || 0) * d2r * 0.5;
      var z = (alphaDeg || 0) * d2r * 0.5;
      var cx = Math.cos(x), sx = Math.sin(x);
      var cy = Math.cos(y), sy = Math.sin(y);
      var cz = Math.cos(z), sz = Math.sin(z);
      var qx = sx * cy * cz - cx * sy * sz;
      var qy = cx * sy * cz + sx * cy * sz;
      var qz = cx * cy * sz + sx * sy * cz;
      var qw = cx * cy * cz - sx * sy * sz;
      var len = Math.hypot(qx, qy, qz, qw) || 1;
      return [qx / len, qy / len, qz / len, qw / len];
    }

    function rotateVecByQuat(v, q) {
      var x = v[0], y = v[1], z = v[2];
      var qx = q[0], qy = q[1], qz = q[2], qw = q[3];
      var ix = qw * x + qy * z - qz * y;
      var iy = qw * y + qz * x - qx * z;
      var iz = qw * z + qx * y - qy * x;
      var iw = -qx * x - qy * y - qz * z;
      return [
        ix * qw + iw * -qx + iy * -qz - iz * -qy,
        iy * qw + iw * -qy + iz * -qx - ix * -qz,
        iz * qw + iw * -qz + ix * -qy - iy * -qx
      ];
    }

    function quatConj(q) {
      return [-q[0], -q[1], -q[2], q[3]];
    }

    function quatMul(a, b) {
      return [
        a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
        a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
        a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
        a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]
      ];
    }

    function normVec3(v) {
      var l = Math.hypot(v[0], v[1], v[2]) || 1;
      return [v[0] / l, v[1] / l, v[2] / l];
    }

    // Feature-rich asymmetrical 3.5 cm Waistband ARCore tracking image (512x512, deterministic PRNG)
    function buildWaistbandTagCanvas(sz) {
      var c = document.createElement("canvas");
      c.width = sz;
      c.height = sz;
      var ctx = c.getContext("2d");
      ctx.fillStyle = "#d4dae0";
      ctx.fillRect(0, 0, sz, sz);
      var m = Math.round(sz * 0.06);
      ctx.strokeStyle = "#000000";
      ctx.lineWidth = Math.max(3, Math.round(sz * 0.025));
      ctx.strokeRect(m, m, sz - 2 * m, sz - 2 * m);

      var cornerSz = Math.round(sz * 0.14);
      var drawCorner = function (cx, cy, filled) {
        ctx.fillStyle = "#000000";
        ctx.fillRect(cx, cy, cornerSz, cornerSz);
        ctx.fillStyle = "#d4dae0";
        ctx.fillRect(cx + Math.round(cornerSz * 0.24), cy + Math.round(cornerSz * 0.24), Math.round(cornerSz * 0.52), Math.round(cornerSz * 0.52));
        if (filled) {
          ctx.fillStyle = "#000000";
          ctx.fillRect(cx + Math.round(cornerSz * 0.4), cy + Math.round(cornerSz * 0.4), Math.round(cornerSz * 0.2), Math.round(cornerSz * 0.2));
        }
      };
      drawCorner(m * 1.6, m * 1.6, true);
      drawCorner(sz - m * 1.6 - cornerSz, m * 1.6, true);
      drawCorner(m * 1.6, sz - m * 1.6 - cornerSz, false);
      drawCorner(sz - m * 1.6 - cornerSz, sz - m * 1.6 - cornerSz, true);

      // Top orientation chevron so rotational orientation is unmistakable
      ctx.fillStyle = "#000000";
      ctx.beginPath();
      ctx.moveTo(sz * 0.5, m * 1.5);
      ctx.lineTo(sz * 0.56, m * 3.1);
      ctx.lineTo(sz * 0.44, m * 3.1);
      ctx.closePath();
      ctx.fill();

      // Asymmetric deterministic feature constellation for ARCore image-tracking
      var seed = 0x53503235;
      var rnd = function () {
        seed = (seed + 0x6D2B79F5) | 0;
        var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
      };
      var g0 = Math.round(sz * 0.25);
      var gSpan = Math.round(sz * 0.5);
      var cell = Math.floor(gSpan / 8);
      for (var r = 0; r < 8; r++) {
        for (var col = 0; col < 8; col++) {
          if (rnd() > 0.46) {
            ctx.fillStyle = "#000000";
            var px = g0 + col * cell;
            var py = g0 + r * cell;
            if ((r + col) % 3 === 0) {
              ctx.beginPath();
              ctx.moveTo(px + cell * 0.5, py + 1);
              ctx.lineTo(px + cell - 1, py + cell * 0.5);
              ctx.lineTo(px + cell * 0.5, py + cell - 1);
              ctx.lineTo(px + 1, py + cell * 0.5);
              ctx.closePath();
              ctx.fill();
            } else {
              ctx.fillRect(px + 1, py + 1, cell - 2, cell - 2);
            }
          }
        }
      }
      return c;
    }

    var shellEl = document.getElementById("ctrlShell");
    var pairControls = document.getElementById("pairControls");
    var pairNote = document.getElementById("pairNote");
    var linkBadge = document.getElementById("ctrlLinkBadge");
    var awakeBtn = document.getElementById("awakeBtn");
    var topLockBtn = document.getElementById("topLockBtn");
    var scanQrBtn = document.getElementById("scanQrBtn");
    var roomInput = document.getElementById("roomInput");
    var linkRoomBtn = document.getElementById("linkRoomBtn");
    var disconnectBtn = document.getElementById("disconnectBtn");
    var roomLabel = document.getElementById("roomLabel");
    var markerStage = document.getElementById("markerStage");
    var touchStage = document.getElementById("touchStage");
    var tpGrid = document.getElementById("tpGrid");
    var tpPuck = document.getElementById("tpPuck");
    var imuReadout = document.getElementById("ctrlImuReadout");
    var gyroBtn = document.getElementById("ctrlGyroBtn");
    var gripBtn = document.getElementById("ctrlGripBtn");
    var padBtn = document.getElementById("ctrlPadBtn");
    var arBtn = document.getElementById("ctrlArBtn");
    var freezeBtn = document.getElementById("ctrlFreezeBtn");
    var tareBtn = document.getElementById("ctrlTareBtn");
    var clutchBtn = document.getElementById("ctrlClutchBtn");
    var lockBtn = document.getElementById("ctrlLockBtn");
    var arHudPanel = document.getElementById("arHudPanel");
    var arPosGuide = document.getElementById("arPosGuide");
    var arStatusText = document.getElementById("arStatusText");
    var arCalBtn = document.getElementById("arCalBtn");
    var arMarkerBtn = document.getElementById("arMarkerBtn");
    var arTagPrintBtn = document.getElementById("arTagPrintBtn");
    var arExitBtn = document.getElementById("arExitBtn");
    var arTagModal = document.getElementById("arTagModal");
    var arTagCanvasHost = document.getElementById("arTagCanvasHost");
    var arTagCloseBtn = document.getElementById("arTagCloseBtn");
    var footprintTitle = document.getElementById("footprintTitle");
    var xrReticle = document.getElementById("xrReticle");
    var xrReticleBadge = document.getElementById("xrReticleBadge");
    var xrReticleCoords = document.getElementById("xrReticleCoords");
    var touchLockShield = document.getElementById("touchLockShield");
    var unlockHoldBtn = document.getElementById("unlockHoldBtn");
    var unlockFill = document.getElementById("unlockFill");
    var unlockLabel = document.getElementById("unlockLabel");
    var probeToast = document.getElementById("probeToast");
    var noSleepVideo = document.getElementById("noSleepVideo");
    var qrModal = document.getElementById("qrModal");
    var qrVideo = document.getElementById("qrVideo");
    var qrStatus = document.getElementById("qrStatus");
    var qrFileInp = document.getElementById("qrFileInp");
    var qrPhotoBtn = document.getElementById("qrPhotoBtn");
    var qrCloseBtn = document.getElementById("qrCloseBtn");

    var rawRoomParam = getParam(location.search, "room") || getParam(location.hash, "room") || "";
    var room = rawRoomParam ? sanitizeRoom(rawRoomParam) : "";
    var sessionToken = (getParam(location.search, "token") || getParam(location.hash, "token") || "").trim();
    var hostPeerId = getParam(location.search, "peer") || getParam(location.hash, "peer") || (room ? "sp2-host-" + room.toLowerCase() : "");
    var sessionId = (window.crypto && typeof window.crypto.randomUUID === "function")
      ? window.crypto.randomUUID()
      : ("sb-" + Math.random().toString(36).slice(2) + "-" + Date.now().toString(36));

    var grip = "body";
    var clutch = false;
    var freeze = false;
    var tareSeq = 0;
    var seq = 0;
    var lastPostMs = 0;
    var quat = [0, 0, 0, 1];
    var gyroActive = false;
    var padActive = false;
    var sensorSource = "idle";
    var imuRefAngles = null;
    var touchLocked = false;
    var wakeLocked = false;
    var noSleepActive = false;
    var brightBoost = false;
    var serverRelayAvailable = false;
    var peerClient = null;
    var rtcConn = null;
    var userIntendedLink = false;
    var connectingRtc = false;
    var streamingStopped = false;
    var bc = null;
    var bcCompat = null;
    var bcPrimaryHostSeen = false;
    var bcCompatHostSeen = false;
    var toastTimer = null;

    var rxDeduper = PROTO.SequenceDeduplicator ? new PROTO.SequenceDeduplicator() : null;
    var pingSeq = 0;
    var pingSentAt = {};
    var lastRttMs = null;
    var clockOffsetMs = 0;

    var deviceCapabilities = {
      hasImu: ("RelativeOrientationSensor" in window) || ("DeviceOrientationEvent" in window),
      hasWebXr: false,
      hasDepthApi: false,
      depthSensing: "unavailable",
      poseMethod: "Local 6-DoF ARCore",
      leverArmM: [0.012, -0.118, 0.004]
    };

    if (navigator.xr && typeof navigator.xr.isSessionSupported === "function") {
      navigator.xr.isSessionSupported("immersive-ar").then(function (ok) {
        deviceCapabilities.hasWebXr = !!ok;
        deviceCapabilities.hasDepthApi = false;
        deviceCapabilities.depthSensing = "unavailable";
        if (rtcConn && rtcConn.open) sendHelloPacket();
      }).catch(function () {});
    }

    var calGuide = {
      region: "neck_bp",
      side: "right",
      presetShort: "ISB",
      calRev: 1,
      postureTitle: "Head Turned 30°–45° Contralaterally",
      postureSteps: "Position patient BEFORE Local 6-DoF ARCore calibration.",
      nonNeutral: true,
      tap1Label: "Sternal Notch",
      tap2Label: "Right Acromion",
      tagHint: "3.5 cm sternum/clavicle tag",
      calMethodLabel: "Local 6-DoF ARCore (depthSensing: unavailable)"
    };

    var xrState = {
      active: false,
      showMarkersInAr: true,
      session: null,
      refSpace: null,
      calStep: 0,
      tap1Asis: null,
      tap1Ant: null,
      tap2Pubis: null,
      antHint: null,
      asisInTag: null,
      latestTipLocal: [0, 0, -0.35],
      latestNegBeamLocal: [0, 0, 1],
      latestTipInTag: null,
      latestTagTracked: false,
      latestCamPitch: null,
      xrRefPitch: null,
      activePayload: null
    };

    function sanitizeMethodLabel(lbl) {
      if (!lbl || /raw\\s*tof|hardware\\s*tof/i.test(String(lbl))) {
        return "Local 6-DoF ARCore (depthSensing: unavailable)";
      }
      return String(lbl);
    }

    function refreshArCalUiFromGuide() {
      if (arPosGuide) {
        arPosGuide.textContent = "📋 Position First (" + calGuide.presetShort + "): " + calGuide.postureTitle + " · " + sanitizeMethodLabel(calGuide.calMethodLabel);
        arPosGuide.classList.toggle("warn", !!calGuide.nonNeutral);
      }
      if (footprintTitle) {
        var rLblMap = {
          head_face: "HEAD / FACE",
          neck_bp: "NECK / SHOULDER",
          thorax_abd: "THORAX / ABDOMEN",
          spine_pain: "LUMBAR SPINE / SACRUM",
          hip: "HIP",
          lower_limb: "THIGH / KNEE / ANKLE / FOOT",
          upper_limb: "ARM / ELBOW / FOREARM / HAND"
        };
        footprintTitle.textContent = "▼ ACOUSTIC FOOTPRINT · PRESS EDGE ONTO " +
          calGuide.side.toUpperCase() + " " + (rLblMap[calGuide.region] || "BODY") + " ▼";
      }
      if (xrState.calStep === 0) {
        arCalBtn.textContent = "📍 Tap 1: " + calGuide.tap1Label;
        arCalBtn.className = "ar-hud-btn prim";
        arStatusText.textContent = "Local 6-DoF ARCore (depthSensing: unavailable) · Touch " + calGuide.tap1Label + " (Tap 1)";
        xrReticleCoords.textContent = "Tap 1 " + calGuide.tap1Label + " → Tap 2 " + calGuide.tap2Label + ", or aim at " + calGuide.tagHint;
      } else if (xrState.calStep === 1) {
        arCalBtn.textContent = "📍 Tap 2: " + calGuide.tap2Label;
        arCalBtn.className = "ar-hud-btn prim";
        arStatusText.textContent = calGuide.tap1Label + " locked · Touch " + calGuide.tap2Label + " & tap Tap 2";
        xrReticleCoords.textContent = "Tap 📍 Tap 2: " + calGuide.tap2Label + " above (or aim rear cam at 3.5cm tag)";
      } else {
        arCalBtn.textContent = "↺ Re-Tap " + calGuide.tap1Label + "→" + calGuide.tap2Label;
        arCalBtn.className = "ar-hud-btn done";
      }
    }

    function applyHostCalGuide(g) {
      if (!g || typeof g !== "object") return;
      if (g.room && room && sanitizeRoom(g.room) !== room) return;
      if (sessionToken && g.token && g.token !== sessionToken) return;
      var nextRegion = g.regionId || g.region;
      var landmarksChanged =
        (nextRegion && nextRegion !== calGuide.region) ||
        (g.side && g.side !== calGuide.side) ||
        (g.tap1Label && g.tap1Label !== calGuide.tap1Label) ||
        (g.tap2Label && g.tap2Label !== calGuide.tap2Label);
      if (nextRegion) calGuide.region = nextRegion;
      if (g.side) calGuide.side = g.side;
      if (g.presetShort) calGuide.presetShort = g.presetShort;
      if (typeof g.calRev === "number") calGuide.calRev = g.calRev;
      if (g.postureTitle) calGuide.postureTitle = g.postureTitle;
      if (g.postureSteps) calGuide.postureSteps = g.postureSteps;
      if (typeof g.nonNeutral === "boolean") calGuide.nonNeutral = g.nonNeutral;
      if (g.tap1Label) calGuide.tap1Label = g.tap1Label;
      if (g.tap2Label) calGuide.tap2Label = g.tap2Label;
      if (g.tagHint) calGuide.tagHint = g.tagHint;
      if (g.calMethodLabel) calGuide.calMethodLabel = sanitizeMethodLabel(g.calMethodLabel);
      if (landmarksChanged && xrState.calStep > 0) {
        xrState.calStep = 0;
        xrState.tap1Asis = null;
        xrState.tap2Pubis = null;
        xrState.asisInTag = null;
      }
      refreshArCalUiFromGuide();
    }

    function showToast(msg, ms) {
      if (toastTimer) clearTimeout(toastTimer);
      probeToast.textContent = msg;
      probeToast.hidden = false;
      toastTimer = setTimeout(function () { probeToast.hidden = true; }, ms || 2400);
    }

    /* ---------------- Always-On Screen Wake Lock & No-Timeout Engine ---------------- */
    var wakeSentinel = null;
    var noSleepStreamStarted = false;
    var noSleepCanvas = document.createElement("canvas");
    noSleepCanvas.width = 2;
    noSleepCanvas.height = 2;
    var noSleepCtx = noSleepCanvas.getContext("2d");

    function updateAwakeUI() {
      var active = wakeLocked || noSleepActive;
      awakeBtn.classList.toggle("on", active);
      awakeBtn.textContent = active ? (brightBoost ? "☀ MAX ✓" : "☀ Awake ✓") : "☀ Awake";
    }

    async function requestWakeLock() {
      if ("wakeLock" in navigator && navigator.wakeLock && typeof navigator.wakeLock.request === "function") {
        try {
          if (!wakeSentinel || wakeSentinel.released) {
            wakeSentinel = await navigator.wakeLock.request("screen");
            wakeLocked = true;
            wakeSentinel.addEventListener("release", function () {
              wakeLocked = false;
              updateAwakeUI();
            });
          } else {
            wakeLocked = true;
          }
        } catch (e) {}
      }
      updateAwakeUI();
    }

    function ensureNoSleepStream() {
      if (!noSleepStreamStarted && noSleepCanvas.captureStream && noSleepVideo) {
        try {
          noSleepCtx.fillStyle = "#ffffff";
          noSleepCtx.fillRect(0, 0, 2, 2);
          var stream = noSleepCanvas.captureStream(1);
          noSleepVideo.srcObject = stream;
          noSleepStreamStarted = true;
        } catch (e) {}
      }
      if (noSleepStreamStarted && noSleepVideo && noSleepVideo.paused) {
        var p = noSleepVideo.play();
        if (p && p.then) {
          p.then(function () { noSleepActive = true; updateAwakeUI(); }).catch(function () {});
        }
      }
    }

    function keepScreenAwakeGesture() {
      requestWakeLock();
      ensureNoSleepStream();
    }

    requestWakeLock();
    document.addEventListener("pointerdown", keepScreenAwakeGesture, { passive: true });
    document.addEventListener("touchstart", keepScreenAwakeGesture, { passive: true });
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") keepScreenAwakeGesture();
    });
    window.addEventListener("focus", keepScreenAwakeGesture);
    setInterval(function () {
      if (document.visibilityState === "visible") {
        if (!wakeSentinel || wakeSentinel.released) requestWakeLock();
        if (noSleepStreamStarted && noSleepVideo && noSleepVideo.paused) ensureNoSleepStream();
        if (noSleepCtx) {
          noSleepCtx.fillStyle = (seq & 1) ? "#ffffff" : "#fefefe";
          noSleepCtx.fillRect(0, 0, 1, 1);
        }
      }
    }, 4000);

    awakeBtn.onclick = function () {
      keepScreenAwakeGesture();
      brightBoost = !brightBoost;
      shellEl.classList.toggle("bright-boost", brightBoost);
      if (brightBoost && document.documentElement.requestFullscreen && !document.fullscreenElement) {
        document.documentElement.requestFullscreen().catch(function () {});
      } else if (!brightBoost && document.exitFullscreen && document.fullscreenElement) {
        document.exitFullscreen().catch(function () {});
      }
      updateAwakeUI();
      showToast("☀ Screen Wake Locked · Anti-Bloom #d4dae0 Active", 2600);
    };

    /* ---------------- Accidental-Touch Lock Shield (Top Zone Only, 1.2s Hold to Unlock) ---------------- */
    var HOLD_UNLOCK_MS = 1200;
    var holdStartMs = 0;
    var holdRaf = 0;

    function setTouchLocked(locked) {
      touchLocked = !!locked;
      shellEl.classList.toggle("is-locked", touchLocked);
      touchLockShield.hidden = !touchLocked;
      if (touchLocked) {
        setClutchState(false);
        padDragging = false;
        setPairDrawerCollapsed(true);
        unlockFill.style.width = "0%";
        unlockLabel.textContent = "🔒 TOUCH LOCKED · Hold 1.2s to Unlock";
        if (navigator.vibrate) navigator.vibrate(35);
      } else {
        cancelUnlockHold();
        if (navigator.vibrate) navigator.vibrate([30, 40, 50]);
        showToast("🔓 Probe Keypad Unlocked", 1600);
      }
    }

    function cancelUnlockHold(showHint) {
      if (holdRaf) { cancelAnimationFrame(holdRaf); holdRaf = 0; }
      holdStartMs = 0;
      unlockFill.style.width = "0%";
      if (touchLocked) {
        unlockLabel.textContent = showHint
          ? "🔒 Keep Holding 1.2s to Unlock…"
          : "🔒 TOUCH LOCKED · Hold 1.2s to Unlock";
      }
    }

    function stepUnlockHold() {
      if (!holdStartMs || !touchLocked) return;
      var elapsed = performance.now() - holdStartMs;
      var pct = Math.min(100, (elapsed / HOLD_UNLOCK_MS) * 100);
      unlockFill.style.width = pct.toFixed(1) + "%";
      if (elapsed >= HOLD_UNLOCK_MS) {
        holdStartMs = 0;
        holdRaf = 0;
        setTouchLocked(false);
        return;
      }
      holdRaf = requestAnimationFrame(stepUnlockHold);
    }

    ["pointerdown", "pointermove", "pointerup", "touchstart", "touchmove", "touchend", "click"].forEach(function (evName) {
      touchLockShield.addEventListener(evName, function (e) {
        if (e.target === unlockHoldBtn || unlockHoldBtn.contains(e.target)) return;
        e.preventDefault();
        e.stopPropagation();
      }, { passive: false });
    });

    unlockHoldBtn.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (unlockHoldBtn.setPointerCapture) {
        try { unlockHoldBtn.setPointerCapture(e.pointerId); } catch (err) {}
      }
      holdStartMs = performance.now();
      unlockLabel.textContent = "🔓 Unlocking… Keep Holding";
      if (holdRaf) cancelAnimationFrame(holdRaf);
      holdRaf = requestAnimationFrame(stepUnlockHold);
    });
    unlockHoldBtn.addEventListener("pointerup", function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (holdStartMs > 0) cancelUnlockHold(true);
    });
    unlockHoldBtn.addEventListener("pointercancel", function () { cancelUnlockHold(false); });
    unlockHoldBtn.addEventListener("lostpointercapture", function () { if (holdStartMs > 0) cancelUnlockHold(false); });

    lockBtn.onclick = function () { setTouchLocked(true); };
    topLockBtn.onclick = function () { setTouchLocked(true); };

    /* ---------------- Room & WebRTC Connection (Protocol v4 + Token Scoping + RTT Sync) ---------------- */
    function buildHelloPacket() {
      seq++;
      var pkt = {
        v: PROTOCOL_VERSION,
        type: "hello",
        room: room || "LINK",
        sessionId: sessionId,
        seq: seq,
        captureTimestampMs: performance.now(),
        clockEpochMs: Date.now(),
        capabilities: {
          hasImu: !!deviceCapabilities.hasImu,
          hasWebXr: !!deviceCapabilities.hasWebXr,
          hasDepthApi: false,
          depthSensing: "unavailable",
          poseMethod: "Local 6-DoF ARCore",
          leverArmM: deviceCapabilities.leverArmM.slice()
        }
      };
      if (sessionToken) pkt.token = sessionToken;
      return pkt;
    }

    function sendHelloPacket() {
      var pkt = buildHelloPacket();
      if (bc) { try { bc.postMessage(pkt); } catch (e) {} }
      if (bcCompat && (!bcPrimaryHostSeen || bcCompatHostSeen)) { try { bcCompat.postMessage(pkt); } catch (e) {} }
      if (rtcConn && rtcConn.open) { try { rtcConn.send(pkt); } catch (e) {} }
    }

    function handleIncomingHostMessage(msg, transport) {
      if (!msg || typeof msg !== "object") return;
      if (msg.room && room && sanitizeRoom(msg.room) !== room) return;
      if (sessionToken && msg.token && msg.token !== sessionToken) return;

      if (transport === "bc") bcPrimaryHostSeen = true;
      else if (transport === "bc_compat") bcCompatHostSeen = true;

      if (rxDeduper && typeof msg.seq === "number" && msg.sessionId) {
        if (!rxDeduper.accept(String(msg.sessionId), "host", msg.seq)) return;
      }

      if (msg.type === "host_cal_guide" || msg.type === "cal_guide") {
        applyHostCalGuide(msg);
      } else if (msg.type === "pong") {
        var tRecv = Date.now();
        var tSent = typeof msg.pingSentMs === "number"
          ? msg.pingSentMs
          : (typeof msg.t === "number" ? msg.t : pingSentAt[msg.pingId]);
        var tServer = typeof msg.clockEpochMs === "number"
          ? msg.clockEpochMs
          : (typeof msg.pingEchoMs === "number" ? msg.pingEchoMs : msg.t);
        if (typeof tSent === "number" && typeof tServer === "number" && PROTO.estimateClockOffsetFromRtt) {
          var est = PROTO.estimateClockOffsetFromRtt(tSent, tServer, tRecv);
          if (lastRttMs === null || est.rttMs <= lastRttMs * 1.35) {
            clockOffsetMs = est.offsetMs;
          } else {
            clockOffsetMs = clockOffsetMs * 0.8 + est.offsetMs * 0.2;
          }
          lastRttMs = est.rttMs;
        }
      } else if (msg.type === "ping") {
        seq++;
        var pongPkt = {
          v: PROTOCOL_VERSION,
          type: "pong",
          room: room || "LINK",
          sessionId: sessionId,
          seq: seq,
          captureTimestampMs: performance.now(),
          clockEpochMs: Date.now(),
          pingId: msg.pingId,
          pingSentMs: typeof msg.pingSentMs === "number" ? msg.pingSentMs : msg.t,
          pingEchoMs: Date.now()
        };
        if (sessionToken) pongPkt.token = sessionToken;
        if (rtcConn && rtcConn.open && transport === "rtc") {
          try { rtcConn.send(pongPkt); } catch (e) {}
        } else if (bc && transport === "bc") {
          try { bc.postMessage(pongPkt); } catch (e) {}
        }
      } else if (msg.type === "disconnect" || msg.type === "session_closed") {
        disconnectSession("host_closed");
      }
    }

    function syncRoomChannel(newRoom) {
      room = sanitizeRoom(newRoom || "LINK");
      roomLabel.textContent = room;
      roomInput.value = room;
      document.title = "SonoBody Probe · " + room;
      bcPrimaryHostSeen = false;
      bcCompatHostSeen = false;
      if (rxDeduper) rxDeduper.reset();
      if (bc) { try { bc.close(); } catch (e) {} bc = null; }
      if (bcCompat) { try { bcCompat.close(); } catch (e) {} bcCompat = null; }
      if (typeof BroadcastChannel !== "undefined") {
        bc = new BroadcastChannel("sonobody-probe-" + room);
        bc.onmessage = function (ev) { handleIncomingHostMessage(ev.data, "bc"); };
        bcCompat = new BroadcastChannel("sonopelvis-probe-" + room);
        bcCompat.onmessage = function (ev) { handleIncomingHostMessage(ev.data, "bc_compat"); };
        sendHelloPacket();
      }
    }

    if (room) syncRoomChannel(room);

    function setPairDrawerCollapsed(collapsed) {
      pairControls.hidden = collapsed;
      pairNote.hidden = collapsed;
    }

    linkBadge.onclick = function () {
      if (touchLocked) return;
      setPairDrawerCollapsed(!pairControls.hidden);
    };

    function updateLinkBadge(customMsg, isWarn) {
      var rtcOpen = !!(rtcConn && rtcConn.open);
      if (disconnectBtn) disconnectBtn.hidden = !(rtcOpen || userIntendedLink || serverRelayAvailable);
      if (customMsg) {
        linkBadge.textContent = customMsg;
        linkBadge.className = "ctrl-pill" + (isWarn ? " warn" : "");
        return;
      }
      var parts = [];
      if (rtcOpen) parts.push("Linked ✓");
      else if (serverRelayAvailable) parts.push("LAN ✓");
      var linked = parts.length > 0;
      linkBadge.textContent = linked ? ("● " + parts[0]) : "Link: Pair ▾";
      linkBadge.className = "ctrl-pill" + (linked ? " ok" : "");
      lockBtn.classList.toggle("ready-pulse", linked && !touchLocked);
      if (linked) setPairDrawerCollapsed(true);
    }

    var privateHostCheck = PROTO.isPrivateHostUrl ? PROTO.isPrivateHostUrl(location.href) : { isPrivate: false };
    var isPrivateHost = !!privateHostCheck.isPrivate;
    if (location.protocol === "https:" && isPrivateHost) {
      fetch("/api/info", { cache: "no-store" })
        .then(function (r) { return r.ok && (r.headers.get("content-type") || "").indexOf("json") >= 0 ? r.json() : null; })
        .then(function (info) {
          if (info && info.ok) {
            serverRelayAvailable = true;
            updateLinkBadge();
          }
        })
        .catch(function () {});
    }

    function stopAllStreams() {
      streamingStopped = true;
      stopQrScanner();
      if (xrState.session || xrState.active) stopXrSession();
      if (relSensor && typeof relSensor.stop === "function") {
        try { relSensor.stop(); } catch (e) {}
      }
      relSensor = null;
      relSensorGotReading = false;
      if (doeAttached) {
        window.removeEventListener("deviceorientation", onDeviceOrientation);
        doeAttached = false;
      }
      gyroActive = false;
      padActive = false;
      sensorSource = "idle";
      if (gyroBtn) {
        gyroBtn.textContent = "🧭 Gyro";
        gyroBtn.classList.remove("active");
      }
      if (bc) { try { bc.close(); } catch (e) {} bc = null; }
      if (bcCompat) { try { bcCompat.close(); } catch (e) {} bcCompat = null; }
    }

    function disconnectSession(reason) {
      userIntendedLink = false;
      connectingRtc = false;
      if (rtcConn) {
        try {
          if (rtcConn.open) rtcConn.send({ v: PROTOCOL_VERSION, type: "freeze", room: room, sessionId: sessionId, seq: ++seq, captureTimestampMs: performance.now(), frozen: true, reason: reason || "disconnect" });
        } catch (e) {}
        try { rtcConn.close(); } catch (e) {}
        rtcConn = null;
      }
      if (peerClient) {
        try { peerClient.destroy(); } catch (e) {}
        peerClient = null;
      }
      stopAllStreams();
      updateLinkBadge("Disconnected", false);
      imuReadout.textContent = "Stream Stopped";
      showToast("⏹ Companion disconnected & sensor streams stopped", 2000);
    }

    if (disconnectBtn) {
      disconnectBtn.onclick = function () {
        if (touchLocked) return;
        disconnectSession("user_disconnect");
      };
    }
    window.addEventListener("pagehide", stopAllStreams);
    window.addEventListener("beforeunload", stopAllStreams);

    function connectToHostPeer(targetRoom, targetPeerId, isAutoRetry, targetToken) {
      streamingStopped = false;
      if (typeof targetToken === "string" && targetToken) {
        sessionToken = targetToken.trim();
      }
      syncRoomChannel(targetRoom);
      hostPeerId = targetPeerId || ("sp2-host-" + room.toLowerCase());
      userIntendedLink = true;
      keepScreenAwakeGesture();

      var PeerCtor = window.Peer || (window.peerjs && window.peerjs.Peer);
      if (!PeerCtor) {
        updateLinkBadge("PeerJS unavailable", true);
        return;
      }
      if (!isAutoRetry) updateLinkBadge("Linking " + room + "…", true);
      connectingRtc = true;
      if (rtcConn) { try { rtcConn.close(); } catch (e) {} rtcConn = null; }
      if (peerClient) { try { peerClient.destroy(); } catch (e) {} peerClient = null; }

      var p = new PeerCtor();
      peerClient = p;
      p.on("open", function () {
        var conn = p.connect(hostPeerId, { serialization: "json", reliable: false });
        conn.on("open", function () {
          connectingRtc = false;
          streamingStopped = false;
          rtcConn = conn;
          if (!isAutoRetry && navigator.vibrate) navigator.vibrate(40);
          updateLinkBadge();
          sendHelloPacket();
          emitPacket(true, "pose");
          if (!isAutoRetry) showToast("✅ Probe Linked · Tap 🔒 LOCK before scanning", 2600);
        });
        conn.on("data", function (msg) {
          updateLinkBadge();
          handleIncomingHostMessage(msg, "rtc");
        });
        conn.on("close", function () {
          connectingRtc = false;
          if (rtcConn === conn) rtcConn = null;
          // Stop streaming sensors/XR when session disconnects if not auto-retrying
          if (!userIntendedLink) {
            stopAllStreams();
          }
          updateLinkBadge();
        });
        conn.on("error", function () {
          connectingRtc = false;
          updateLinkBadge("Reconnecting…", true);
        });
      });
      p.on("error", function (err) {
        connectingRtc = false;
        var msg = (err && err.type === "peer-unavailable") ? ("Room " + room + " waiting…") : "Signal retry…";
        updateLinkBadge(msg, true);
        if (!isAutoRetry) setPairDrawerCollapsed(false);
      });
    }

    setInterval(function () {
      if (streamingStopped) return;
      if (rtcConn && rtcConn.open) {
        pingSeq++;
        var tNow = Date.now();
        pingSentAt[pingSeq] = tNow;
        var pingPkt = {
          v: PROTOCOL_VERSION,
          type: "ping",
          room: room || "LINK",
          sessionId: sessionId,
          seq: ++seq,
          captureTimestampMs: performance.now(),
          clockEpochMs: tNow,
          pingId: pingSeq,
          pingSentMs: tNow,
          t: tNow
        };
        if (sessionToken) pingPkt.token = sessionToken;
        try { rtcConn.send(pingPkt); } catch (e) {}
      } else if (userIntendedLink && room && hostPeerId && !connectingRtc) {
        if (peerClient && peerClient.disconnected && !peerClient.destroyed) {
          try { peerClient.reconnect(); } catch (e) { connectToHostPeer(room, hostPeerId, true); }
        } else {
          connectToHostPeer(room, hostPeerId, true);
        }
      }
    }, 3000);

    linkRoomBtn.onclick = function () {
      if (touchLocked) return;
      var parsed = parsePairingPayload(roomInput.value);
      if (!parsed) {
        updateLinkBadge("Enter 4-letter Code", true);
        return;
      }
      connectToHostPeer(parsed.room, parsed.peer, false, parsed.token);
    };
    roomInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); linkRoomBtn.click(); }
    });

    /* ---------------- Multi-Scale Camera QR Scanner ---------------- */
    var qrStream = null;
    var qrTimer = null;
    var qrBusy = false;
    var qrCanvas = document.createElement("canvas");
    var qrCtx = qrCanvas.getContext("2d", { willReadFrequently: true });
    var nativeBarcodeDetector = null;
    if ("BarcodeDetector" in window) {
      try {
        nativeBarcodeDetector = new window.BarcodeDetector({ formats: ["qr_code"] });
      } catch (e) {
        nativeBarcodeDetector = null;
      }
    }

    function stopQrScanner() {
      if (qrTimer) { clearInterval(qrTimer); qrTimer = null; }
      qrBusy = false;
      if (qrStream) {
        qrStream.getTracks().forEach(function (t) { t.stop(); });
        qrStream = null;
      }
      qrVideo.srcObject = null;
      qrModal.hidden = true;
    }

    function handleDecodedQr(text) {
      var parsed = parsePairingPayload(text);
      if (!parsed) return false;
      stopQrScanner();
      connectToHostPeer(parsed.room, parsed.peer, false, parsed.token);
      return true;
    }

    function runJsQrOnRegion(srcEl, sx, sy, sw, sh, outW, outH) {
      var jsqrFn = window.jsQR && (window.jsQR.default || window.jsQR);
      if (!jsqrFn || sw < 16 || sh < 16) return false;
      qrCanvas.width = outW;
      qrCanvas.height = outH;
      qrCtx.imageSmoothingEnabled = false;
      qrCtx.drawImage(srcEl, sx, sy, sw, sh, 0, 0, outW, outH);
      var data = qrCtx.getImageData(0, 0, outW, outH);
      var code = jsqrFn(data.data, outW, outH, { inversionAttempts: "attemptBoth" });
      if (code && code.data && handleDecodedQr(code.data)) return true;
      return false;
    }

    function decodeQrImageSource(imgEl) {
      var nw = imgEl.naturalWidth || imgEl.videoWidth || imgEl.width || 640;
      var nh = imgEl.naturalHeight || imgEl.videoHeight || imgEl.height || 480;
      var crops = [0.46, 0.28];
      for (var ci = 0; ci < crops.length; ci++) {
        var frac = crops[ci];
        var side = Math.round(Math.min(nw, nh) * frac);
        if (side >= 48) {
          var sx = Math.round((nw - side) * 0.5);
          var sy = Math.round((nh - side) * 0.5);
          var outSide = Math.min(640, Math.max(360, side));
          if (runJsQrOnRegion(imgEl, sx, sy, side, side, outSide, outSide)) return true;
        }
      }
      var widths = [640, 1024];
      for (var wi = 0; wi < widths.length; wi++) {
        var w = Math.min(nw, widths[wi]);
        var h = Math.max(120, Math.round(w * nh / (nw || 1)));
        if (runJsQrOnRegion(imgEl, 0, 0, nw, nh, w, h)) return true;
      }
      return false;
    }

    qrPhotoBtn.onclick = function () {
      qrFileInp.value = "";
      qrFileInp.click();
    };
    qrFileInp.onchange = function () {
      var file = qrFileInp.files && qrFileInp.files[0];
      if (!file) return;
      qrStatus.textContent = "Reading QR from photo…";
      var reader = new FileReader();
      reader.onload = function () {
        var img = new Image();
        img.onload = async function () {
          if (nativeBarcodeDetector) {
            try {
              var codes = await nativeBarcodeDetector.detect(img);
              if (codes && codes.length && codes[0].rawValue && handleDecodedQr(codes[0].rawValue)) return;
            } catch (e) {}
          }
          if (!decodeQrImageSource(img)) {
            qrStatus.textContent = "QR not clear — click the QR on your computer to enlarge it, move closer, or type the 4-letter Room Code.";
          }
        };
        img.onerror = function () {
          qrStatus.textContent = "Could not read photo — try again or enter the 4-letter Room Code.";
        };
        img.src = String(reader.result || "");
      };
      reader.readAsDataURL(file);
    };

    async function startQrScanner() {
      if (touchLocked) return;
      qrModal.hidden = false;
      if (!window.isSecureContext) {
        qrStatus.textContent = "Browser blocks live camera on local files. Tap 📸 Snap QR Photo below (or open via HTTPS):";
        return;
      }
      qrStatus.textContent = "Starting high-res rear camera…";
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        qrStatus.textContent = "Live camera unavailable — tap 📸 Snap QR Photo below or type the 4-letter Room Code.";
        return;
      }
      try {
        qrStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false
        });
        qrVideo.srcObject = qrStream;
        await qrVideo.play();
        qrStatus.textContent = "Center the computer's QR code inside the green reticle…";
        var tickCount = 0;
        qrTimer = setInterval(async function () {
          if (qrBusy || qrVideo.readyState < 2 || !qrVideo.videoWidth) return;
          qrBusy = true;
          tickCount++;
          try {
            if (nativeBarcodeDetector) {
              try {
                var found = await nativeBarcodeDetector.detect(qrVideo);
                if (found && found.length && found[0].rawValue && handleDecodedQr(found[0].rawValue)) {
                  qrBusy = false;
                  return;
                }
              } catch (e) {}
            }
            var vw = qrVideo.videoWidth, vh = qrVideo.videoHeight;
            var cropSide = Math.round(Math.min(vw, vh) * 0.52);
            var sx = Math.round((vw - cropSide) * 0.5);
            var sy = Math.round((vh - cropSide) * 0.5);
            if (runJsQrOnRegion(qrVideo, sx, sy, cropSide, cropSide, Math.min(520, cropSide), Math.min(520, cropSide))) {
              qrBusy = false;
              return;
            }
            if ((tickCount & 1) === 0) {
              var fw = Math.min(640, vw);
              var fh = Math.max(240, Math.round(fw * vh / vw));
              runJsQrOnRegion(qrVideo, 0, 0, vw, vh, fw, fh);
            }
          } finally {
            qrBusy = false;
          }
        }, 95);
      } catch (err) {
        qrStatus.textContent = "Live camera blocked — tap 📸 Snap QR Photo below or enter the 4-letter Room Code.";
      }
    }

    scanQrBtn.onclick = function () { startQrScanner(); };
    qrCloseBtn.onclick = function () { stopQrScanner(); };

    /* ---------------- Packet Emission (60 Hz CompanionPacketV4) ---------------- */
    var posting = false;
    function mapProtocolSource(packetType) {
      if (packetType === "cal_tap") return "cal_tap";
      if (xrState.active || sensorSource === "webxr") return "webxr";
      if (sensorSource === "touchpad") return "touch";
      if (sensorSource === "aruco") return "aruco";
      return "imu";
    }

    function emitPacket(force, packetType, extraTap) {
      if (streamingStopped) return;
      var now = performance.now();
      if (!force && now - lastPostMs < 16) return;
      lastPostMs = now;
      seq++;
      var pktType = packetType || "pose";
      var pkt = {
        v: PROTOCOL_VERSION,
        type: pktType,
        room: room || "LINK",
        sessionId: sessionId,
        seq: seq,
        captureTimestampMs: now,
        clockEpochMs: Date.now(),
        clockOffsetMs: clockOffsetMs,
        source: mapProtocolSource(pktType),
        q: [quat[0], quat[1], quat[2], quat[3]],
        frozen: freeze,
        grip: grip,
        clutch: clutch,
        tareSeq: tareSeq,
        freeze: freeze,
        sensor: sensorSource,
        t: Date.now()
      };
      if (sessionToken) pkt.token = sessionToken;
      if (lastRttMs !== null) pkt.rttMs = lastRttMs;
      if (xrState.active && xrState.activePayload) {
        pkt.xr = xrState.activePayload;
      }
      if (extraTap) {
        pkt.tap = extraTap;
      }
      if (bc) { try { bc.postMessage(pkt); } catch (e) {} }
      if (bcCompat && (!bcPrimaryHostSeen || bcCompatHostSeen)) { try { bcCompat.postMessage(pkt); } catch (e) {} }
      if (rtcConn && rtcConn.open) { try { rtcConn.send(pkt); } catch (e) {} }
      if (serverRelayAvailable && (!posting || force) && room) {
        posting = true;
        var postUrl = "/api/imu?room=" + encodeURIComponent(room) + (sessionToken ? ("&token=" + encodeURIComponent(sessionToken)) : "");
        var hdrs = { "Content-Type": "application/json" };
        if (sessionToken) hdrs["X-SonoBody-Token"] = sessionToken;
        fetch(postUrl, {
          method: "POST",
          headers: hdrs,
          body: JSON.stringify(pkt),
          keepalive: true
        }).catch(function () {}).finally(function () { posting = false; });
      }
    }

    /* ---------------- Priority 2: Primary RelativeOrientationSensor ('screen', 60Hz) + deviceorientation fallback ---------------- */
    var relSensor = null;
    var relSensorGotReading = false;
    var doeAttached = false;

    function wrap180(deg) {
      return ((deg + 540) % 360) - 180;
    }

    function computeAnglesFromQuat(q) {
      var vNegX = rotateVecByQuat([-1, 0, 0], q);
      var vScreen = rotateVecByQuat([0, 0, 1], q);
      var vBeam = rotateVecByQuat([0, -1, 0], q);
      var r2d = 180 / Math.PI;
      var sgn = (vScreen[2] - vBeam[2]) >= 0 ? 1 : -1;
      var signedDenom = sgn * Math.hypot(vScreen[2], vBeam[2]);
      return {
        rot: -Math.atan2(vNegX[2], signedDenom) * r2d,
        tilt: Math.atan2(vBeam[2], vScreen[2]) * r2d
      };
    }

    function updateReadoutFromQuat(q) {
      var cur = computeAnglesFromQuat(q);
      if (!imuRefAngles) imuRefAngles = { rot: cur.rot, tilt: cur.tilt };
      var relRot = wrap180(cur.rot - imuRefAngles.rot);
      var relTilt = wrap180(cur.tilt - imuRefAngles.tilt);
      imuReadout.textContent = "ROT " + relRot.toFixed(0) + "° · TILT " + relTilt.toFixed(0) + "°";
    }

    function applyEulerOrientation(alpha, beta, gamma) {
      quat = w3cEulerToQuat(alpha, beta, gamma);
      updateReadoutFromQuat(quat);
      emitPacket(false);
    }

    function onDeviceOrientation(ev) {
      if (relSensorGotReading || xrState.active) return;
      if (ev.alpha === null && ev.beta === null && ev.gamma === null) return;
      gyroActive = true;
      sensorSource = "deviceorientation";
      gyroBtn.textContent = "✅ Gyro";
      gyroBtn.classList.add("active");
      applyEulerOrientation(ev.alpha || 0, ev.beta == null ? 0 : ev.beta, ev.gamma || 0);
    }

    function attachDeviceOrientationFallback() {
      if (doeAttached || relSensorGotReading) return;
      doeAttached = true;
      window.addEventListener("deviceorientation", onDeviceOrientation);
    }

    function startPrimaryOrientationSensor() {
      if (relSensor) {
        if (!relSensorGotReading) attachDeviceOrientationFallback();
        return;
      }
      if (typeof window.RelativeOrientationSensor === "function") {
        try {
          relSensor = new window.RelativeOrientationSensor({ frequency: 60, referenceFrame: "screen" });
          relSensor.addEventListener("reading", function () {
            if (xrState.active) return;
            var q = relSensor && relSensor.quaternion;
            if (!q || q.length < 4) return;
            var len = Math.hypot(q[0], q[1], q[2], q[3]) || 1;
            quat = [q[0] / len, q[1] / len, q[2] / len, q[3] / len];
            relSensorGotReading = true;
            gyroActive = true;
            sensorSource = "rel-sensor";
            if (doeAttached) {
              window.removeEventListener("deviceorientation", onDeviceOrientation);
              doeAttached = false;
            }
            gyroBtn.textContent = "✅ 60Hz IMU";
            gyroBtn.classList.add("active");
            updateReadoutFromQuat(quat);
            emitPacket(false);
          });
          relSensor.addEventListener("error", function () {
            relSensor = null;
            attachDeviceOrientationFallback();
          });
          relSensor.start();
          setTimeout(function () {
            if (!relSensorGotReading) attachDeviceOrientationFallback();
          }, 450);
          return;
        } catch (e) {
          relSensor = null;
        }
      }
      attachDeviceOrientationFallback();
    }

    gyroBtn.onclick = async function () {
      if (touchLocked) return;
      keepScreenAwakeGesture();
      if (!window.isSecureContext) {
        imuReadout.textContent = "Needs HTTPS · Gimbal On";
        setPadVisible(true);
        return;
      }
      try {
        if (typeof DeviceOrientationEvent !== "undefined" && typeof DeviceOrientationEvent.requestPermission === "function") {
          var res = await DeviceOrientationEvent.requestPermission();
          if (res !== "granted") {
            imuReadout.textContent = "Gyro denied · Gimbal On";
            setPadVisible(true);
            return;
          }
        }
        gyroBtn.textContent = "✅ Gyro";
        gyroBtn.classList.add("active");
        startPrimaryOrientationSensor();
        emitPacket(true);
        setTimeout(function () {
          if (!gyroActive && !xrState.active) {
            imuReadout.textContent = "Motion Off · Gimbal On";
            setPadVisible(true);
          }
        }, 1200);
      } catch (err) {
        imuReadout.textContent = "Needs HTTPS · Gimbal On";
        setPadVisible(true);
      }
    };

    if (window.isSecureContext && typeof DeviceOrientationEvent !== "undefined" && typeof DeviceOrientationEvent.requestPermission !== "function") {
      startPrimaryOrientationSensor();
    }

    /* ---------------- Priority 4: S25 Chrome WebXR ARCore 6-DoF Mode ---------------- */
    var xrGlCanvas = null;
    var xrGl = null;

    function syncArMarkerVisibility() {
      if (!xrState.active) {
        xrReticle.hidden = true;
        markerStage.hidden = padActive;
        return;
      }
      var showMk = !!xrState.showMarkersInAr && !padActive;
      markerStage.hidden = !showMk;
      xrReticle.hidden = showMk;
      if (arMarkerBtn) {
        arMarkerBtn.textContent = xrState.showMarkersInAr ? "👁 Markers" : "📷 Cam";
        arMarkerBtn.classList.toggle("done", !!xrState.showMarkersInAr);
      }
    }

    function updateXrUiState(on) {
      xrState.active = on;
      shellEl.classList.toggle("xr-active", on);
      arBtn.classList.toggle("xr-on", on);
      arBtn.textContent = on ? "🚀 AR ON" : "🚀 6-DoF AR";
      arHudPanel.hidden = !on;
      syncArMarkerVisibility();
      xrState.xrRefPitch = null;
      xrState.latestCamPitch = null;
      if (!on) {
        xrState.activePayload = null;
        xrState.calStep = 0;
        refreshArCalUiFromGuide();
        if (relSensorGotReading) sensorSource = "rel-sensor";
        else if (gyroActive) sensorSource = "deviceorientation";
      } else {
        refreshArCalUiFromGuide();
      }
    }

    function stopXrSession() {
      var s = xrState.session;
      xrState.session = null;
      xrState.refSpace = null;
      updateXrUiState(false);
      if (s && typeof s.end === "function") {
        s.end().catch(function () {});
      }
    }

    function handleXrCalTap() {
      var tapStep = 1;
      if (xrState.calStep === 0 || xrState.calStep >= 2) {
        tapStep = 1;
        xrState.tap1Asis = xrState.latestTipLocal ? xrState.latestTipLocal.slice() : [0, 0, -0.35];
        xrState.tap1Ant = xrState.latestNegBeamLocal ? xrState.latestNegBeamLocal.slice() : [0, 0, 1];
        xrState.tap2Pubis = null;
        if (xrState.latestTipInTag) xrState.asisInTag = xrState.latestTipInTag.slice();
        if (xrState.latestCamPitch !== null) xrState.xrRefPitch = xrState.latestCamPitch;
        xrState.calStep = 1;
        refreshArCalUiFromGuide();
        if (navigator.vibrate) navigator.vibrate(30);
      } else if (xrState.calStep === 1) {
        tapStep = 2;
        xrState.tap2Pubis = xrState.latestTipLocal ? xrState.latestTipLocal.slice() : [0.12, -0.09, -0.35];
        var ant2 = xrState.latestNegBeamLocal || [0, 0, 1];
        var ant1 = xrState.tap1Ant || [0, 0, 1];
        xrState.antHint = normVec3([ant1[0] + ant2[0], ant1[1] + ant2[1], ant1[2] + ant2[2]]);
        if (xrState.latestCamPitch !== null) xrState.xrRefPitch = xrState.latestCamPitch;
        xrState.calStep = 2;
        refreshArCalUiFromGuide();
        arStatusText.textContent = calGuide.presetShort + " (" + calGuide.side + ") Local 6-DoF ARCore Calibrated ✓";
        if (navigator.vibrate) navigator.vibrate([25, 35, 25]);
      }
      if (xrState.active) {
        var depthProv = xrState.latestTagTracked ? "webxr_image_tracking" : "webxr_vio_pose";
        xrState.activePayload = {
          mode: xrState.latestTagTracked ? "waist_tag" : "asis_pubis",
          tip: xrState.latestTagTracked && xrState.latestTipInTag ? xrState.latestTipInTag : xrState.latestTipLocal,
          q: quat.slice(),
          asis: xrState.latestTagTracked ? xrState.asisInTag : xrState.tap1Asis,
          pubis: xrState.tap2Pubis,
          antHint: xrState.antHint,
          tagTracked: xrState.latestTagTracked,
          depthProvenance: depthProv
        };
        var tapPayload = {
          step: tapStep,
          tip: xrState.latestTipLocal ? xrState.latestTipLocal.slice() : [0, 0, -0.35],
          q: quat.slice(),
          negBeam: xrState.latestNegBeamLocal ? xrState.latestNegBeamLocal.slice() : [0, 0, 1],
          calRev: calGuide.calRev || 1,
          depthProvenance: "webxr_vio_pose"
        };
        emitPacket(true, "cal_tap", tapPayload);
      }
    }

    function onXrFrame(t, frame) {
      var session = xrState.session;
      if (!session) return;
      session.requestAnimationFrame(onXrFrame);

      if (xrGl && session.renderState && session.renderState.baseLayer) {
        xrGl.bindFramebuffer(xrGl.FRAMEBUFFER, session.renderState.baseLayer.framebuffer);
        xrGl.clearColor(0, 0, 0, 0);
        xrGl.clear(xrGl.COLOR_BUFFER_BIT);
      }

      if (!xrState.refSpace) return;
      var vp = frame.getViewerPose(xrState.refSpace);
      if (!vp || !vp.transform) return;

      var pos = vp.transform.position;
      var ori = vp.transform.orientation;
      var pCam = [pos.x, pos.y, pos.z];
      var qCam = [ori.x, ori.y, ori.z, ori.w];

      // Bottom charging-port contact point relative to camera rig (~11.8 cm down)
      var lever = rotateVecByQuat([0.012, -0.118, 0.004], qCam);
      var tipLocal = [pCam[0] + lever[0], pCam[1] + lever[1], pCam[2] + lever[2]];
      var negBeamLocal = rotateVecByQuat([0, 1, 0], qCam);
      xrState.latestTipLocal = tipLocal;
      xrState.latestNegBeamLocal = negBeamLocal;

      var usedTag = false;
      if (typeof frame.getImageTrackingResults === "function") {
        try {
          var results = frame.getImageTrackingResults();
          if (results && results.length > 0 && results[0] && (results[0].trackingState === "tracked" || results[0].trackingState === "emulated")) {
            var tagPose = frame.getPose(results[0].imageSpace, xrState.refSpace);
            if (tagPose && tagPose.transform) {
              var tp = tagPose.transform.position;
              var tq = tagPose.transform.orientation;
              var qTag = [tq.x, tq.y, tq.z, tq.w];
              var qTagConj = quatConj(qTag);
              var relPos = rotateVecByQuat([tipLocal[0] - tp.x, tipLocal[1] - tp.y, tipLocal[2] - tp.z], qTagConj);
              var qRel = quatMul(qTagConj, qCam);
              xrState.latestTipInTag = relPos;
              xrState.latestTagTracked = results[0].trackingState === "tracked";
              xrState.activePayload = {
                mode: "waist_tag",
                tip: relPos,
                q: qRel,
                asis: xrState.asisInTag,
                tagTracked: xrState.latestTagTracked,
                depthProvenance: "webxr_image_tracking"
              };
              usedTag = true;
              xrReticleBadge.textContent = "🏷 Mode B Body Tag Locked (" + calGuide.presetShort + " ✓ · Local 6-DoF ARCore)";
              xrReticleCoords.textContent = "Rel (" + (relPos[0] * 100).toFixed(1) + ", " + (relPos[1] * 100).toFixed(1) + ", " + (relPos[2] * 100).toFixed(1) + ") cm";
            }
          }
        } catch (e) {}
      }

      if (!usedTag) {
        xrState.latestTagTracked = false;
        xrState.latestTipInTag = null;
        xrState.activePayload = {
          mode: "asis_pubis",
          tip: tipLocal,
          q: qCam,
          asis: xrState.tap1Asis,
          pubis: xrState.tap2Pubis,
          antHint: xrState.antHint,
          depthProvenance: "webxr_vio_pose"
        };
        if (xrState.calStep === 0) {
          xrReticleBadge.textContent = "🚀 Local 6-DoF ARCore (depthSensing: unavailable) · Touch " + calGuide.tap1Label;
          xrReticleCoords.textContent = "Tap 📍 Tap 1: " + calGuide.tap1Label + ", then Tap 2: " + calGuide.tap2Label;
        } else if (xrState.calStep === 1) {
          xrReticleBadge.textContent = "🚀 " + calGuide.tap1Label + " Set · Touch " + calGuide.tap2Label;
          xrReticleCoords.textContent = "Tap 📍 Tap 2: " + calGuide.tap2Label + " above (or aim rear cam at 3.5cm tag)";
        } else {
          xrReticleBadge.textContent = "🚀 Mode A Local 6-DoF ARCore " + calGuide.presetShort + " (" + calGuide.side + ") ✓";
          xrReticleCoords.textContent = "Tip (" + (tipLocal[0] * 100).toFixed(1) + ", " + (tipLocal[1] * 100).toFixed(1) + ", " + (tipLocal[2] * 100).toFixed(1) + ") cm";
        }
      }

      sensorSource = "webxr";
      quat = qCam;
      var vBeamW = rotateVecByQuat([0, -1, 0], qCam);
      var vScreenW = rotateVecByQuat([0, 0, 1], qCam);
      var camPitchDeg = Math.atan2(vBeamW[1], vScreenW[1]) * (180 / Math.PI);
      xrState.latestCamPitch = camPitchDeg;
      if (xrState.xrRefPitch === null) xrState.xrRefPitch = camPitchDeg;
      var xrRelTilt = wrap180(camPitchDeg - xrState.xrRefPitch);
      imuReadout.textContent = (usedTag ? "AR Tag" : ("ARCore " + (xrState.calStep >= 2 ? "6-DoF" : "Cal " + xrState.calStep + "/2"))) + " · TILT " + xrRelTilt.toFixed(0) + "°";
      emitPacket(false);
    }

    async function toggleWebXr6Dof() {
      if (touchLocked) return;
      keepScreenAwakeGesture();
      if (xrState.active || xrState.session) {
        stopXrSession();
        return;
      }
      if (!navigator.xr || typeof navigator.xr.isSessionSupported !== "function") {
        arHudPanel.hidden = false;
        arStatusText.textContent = "WebXR immersive-ar requires Chrome Android on ARCore device (e.g. S25)";
        showToast("WebXR immersive-ar not supported in this browser", 2600);
        return;
      }
      try {
        var supported = await navigator.xr.isSessionSupported("immersive-ar");
        if (!supported) {
          arHudPanel.hidden = false;
          arStatusText.textContent = "ARCore immersive-ar unavailable on this device";
          showToast("WebXR immersive-ar unavailable on this device", 2600);
          return;
        }
        var waistCanvas = buildWaistbandTagCanvas(512);
        var waistBitmap = null;
        if (typeof createImageBitmap === "function") {
          try { waistBitmap = await createImageBitmap(waistCanvas); } catch (e) {}
        }

        var sessionOpts = {
          requiredFeatures: ["local"],
          optionalFeatures: ["dom-overlay", "image-tracking"],
          domOverlay: { root: shellEl }
        };
        if (waistBitmap) {
          sessionOpts.trackedImages = [{ image: waistBitmap, widthInMeters: 0.035 }];
        }

        var session = null;
        try {
          session = await navigator.xr.requestSession("immersive-ar", sessionOpts);
        } catch (firstErr) {
          delete sessionOpts.trackedImages;
          sessionOpts.optionalFeatures = ["dom-overlay"];
          session = await navigator.xr.requestSession("immersive-ar", sessionOpts);
        }

        if (!xrGlCanvas) {
          xrGlCanvas = document.createElement("canvas");
          xrGl = xrGlCanvas.getContext("webgl2", { xrCompatible: true, alpha: true })
              || xrGlCanvas.getContext("webgl", { xrCompatible: true, alpha: true });
        }
        if (xrGl && typeof xrGl.makeXRCompatible === "function") {
          try { await xrGl.makeXRCompatible(); } catch (e) {}
        }
        if (xrGl && typeof window.XRWebGLLayer === "function") {
          await session.updateRenderState({ baseLayer: new window.XRWebGLLayer(session, xrGl) });
        }

        xrState.session = session;
        xrState.refSpace = await session.requestReferenceSpace("local");
        xrState.calStep = 0;
        sensorSource = "webxr";
        updateXrUiState(true);
        session.addEventListener("end", function () {
          xrState.session = null;
          xrState.refSpace = null;
          updateXrUiState(false);
        });
        session.requestAnimationFrame(onXrFrame);
      } catch (err) {
        arHudPanel.hidden = false;
        arStatusText.textContent = "WebXR error: " + (err && err.message ? err.message : String(err));
      }
    }

    arBtn.onclick = function () { toggleWebXr6Dof(); };
    arExitBtn.onclick = function () { stopXrSession(); };
    arCalBtn.onclick = function () { handleXrCalTap(); };
    arMarkerBtn.onclick = function () {
      xrState.showMarkersInAr = !xrState.showMarkersInAr;
      syncArMarkerVisibility();
      showToast(xrState.showMarkersInAr
        ? "👁 Anti-Bloom Markers Visible (Webcam + 6-DoF AR Hybrid ✓)"
        : "📷 Rear Camera View Clear (Aim at 3.5cm Tag)", 2200);
    };
    arTagPrintBtn.onclick = function () {
      if (!arTagCanvasHost.firstChild) {
        arTagCanvasHost.appendChild(buildWaistbandTagCanvas(512));
      }
      arTagModal.hidden = false;
    };
    arTagCloseBtn.onclick = function () { arTagModal.hidden = true; };

    /* ---------------- Touch Gimbal Pad ---------------- */
    var padRotDeg = 0, padTiltDeg = 0, padDragging = false;
    function setPadVisible(vis) {
      padActive = vis;
      touchStage.hidden = !vis;
      syncArMarkerVisibility();
      padBtn.classList.toggle("active", vis);
    }
    padBtn.onclick = function () {
      if (touchLocked) return;
      setPadVisible(!padActive);
    };

    function updatePadFromPointer(e) {
      var rect = tpGrid.getBoundingClientRect();
      var nx = Math.max(-1, Math.min(1, ((e.clientX - rect.left) / (rect.width || 1)) * 2 - 1));
      var ny = Math.max(-1, Math.min(1, ((e.clientY - rect.top) / (rect.height || 1)) * 2 - 1));
      tpPuck.style.left = (50 + nx * 44) + "%";
      tpPuck.style.top = (50 + ny * 44) + "%";
      padRotDeg = nx * 95;
      padTiltDeg = -ny * 42;
      sensorSource = "touchpad";
      applyEulerOrientation(0, padTiltDeg, padRotDeg);
    }
    tpGrid.addEventListener("pointerdown", function (e) {
      if (touchLocked) return;
      e.preventDefault();
      padDragging = true;
      if (tpGrid.setPointerCapture) tpGrid.setPointerCapture(e.pointerId);
      updatePadFromPointer(e);
    });
    tpGrid.addEventListener("pointermove", function (e) {
      if (!padDragging || touchLocked) return;
      e.preventDefault();
      updatePadFromPointer(e);
    });
    tpGrid.addEventListener("pointerup", function () { padDragging = false; });
    tpGrid.addEventListener("pointercancel", function () { padDragging = false; });
    tpGrid.addEventListener("dblclick", function () {
      if (touchLocked) return;
      tpPuck.style.left = "50%"; tpPuck.style.top = "50%";
      applyEulerOrientation(0, 0, 0);
    });

    /* ---------------- Grip, Freeze, Tare, Clutch ---------------- */
    function applyGripUI(g) {
      grip = g;
      gripBtn.textContent = g === "body" ? "🩺 Body" : g === "standing" ? "🧍 Stand" : "📱 Flat";
      shellEl.classList.toggle("body-grip", g === "body");
    }
    gripBtn.onclick = function () {
      if (touchLocked) return;
      var next = grip === "body" ? "standing" : grip === "standing" ? "flat" : "body";
      applyGripUI(next);
      emitPacket(true);
    };
    freezeBtn.onclick = function () {
      if (touchLocked) return;
      freeze = !freeze;
      freezeBtn.classList.toggle("active", freeze);
      freezeBtn.textContent = freeze ? "❄ Frozen" : "❄ Freeze";
      emitPacket(true, "freeze");
    };
    tareBtn.onclick = function () {
      if (touchLocked) return;
      tareSeq++;
      imuRefAngles = computeAnglesFromQuat(quat);
      if (xrState.latestCamPitch !== null) xrState.xrRefPitch = xrState.latestCamPitch;
      if (!xrState.active) updateReadoutFromQuat(quat);
      tareBtn.classList.add("flash");
      setTimeout(function () { tareBtn.classList.remove("flash"); }, 180);
      emitPacket(true, "tare");
    };
    function setClutchState(held) {
      if (clutch === held) return;
      clutch = held;
      clutchBtn.classList.toggle("held", clutch);
      emitPacket(true);
    }
    clutchBtn.addEventListener("pointerdown", function (e) {
      if (touchLocked) return;
      e.preventDefault();
      if (clutchBtn.setPointerCapture) clutchBtn.setPointerCapture(e.pointerId);
      setClutchState(true);
    });
    clutchBtn.addEventListener("pointerup", function (e) { e.preventDefault(); setClutchState(false); });
    clutchBtn.addEventListener("pointercancel", function () { setClutchState(false); });
    clutchBtn.addEventListener("lostpointercapture", function () { setClutchState(false); });

    setInterval(function () {
      if (streamingStopped) return;
      var hasActiveLink = (rtcConn && rtcConn.open) || serverRelayAvailable || bcPrimaryHostSeen || bcCompatHostSeen;
      if (hasActiveLink || (userIntendedLink && (gyroActive || padActive || xrState.active))) {
        emitPacket(true);
      }
    }, 500);

    if (hostPeerId && room) {
      connectToHostPeer(room, hostPeerId, false, sessionToken);
    } else {
      updateLinkBadge();
    }

    window.__SP_CTRL = {
      setOrientation: function (a, b, g) { streamingStopped = false; applyEulerOrientation(a, b, g); },
      setClutch: function (held) { if (!touchLocked) setClutchState(held); },
      triggerTare: function () { tareBtn.click(); },
      setGrip: function (g) { if (!touchLocked) { applyGripUI(g); emitPacket(true); } },
      setFreeze: function (f) {
        if (touchLocked) return;
        freeze = f;
        freezeBtn.classList.toggle("active", freeze);
        freezeBtn.textContent = freeze ? "❄ Frozen" : "❄ Freeze";
        emitPacket(true, "freeze");
      },
      setLocked: function (locked) { setTouchLocked(locked); },
      applyQrText: function (txt) { return handleDecodedQr(txt); },
      decodeQrImage: function (imgEl) { return decodeQrImageSource(imgEl); },
      connectRoom: function (r, p, tok) { connectToHostPeer(r, p, false, tok); },
      disconnect: function (reason) { disconnectSession(reason || "api_disconnect"); },
      stopAllStreams: function () { stopAllStreams(); },
      handleHostMessage: function (msg, transport) { handleIncomingHostMessage(msg, transport || "bc"); },
      getProtocolInfo: function () {
        return {
          version: PROTOCOL_VERSION,
          sessionId: sessionId,
          room: room,
          hasToken: !!sessionToken,
          rttMs: lastRttMs,
          clockOffsetMs: clockOffsetMs,
          capabilities: Object.assign({}, deviceCapabilities),
          streamingStopped: streamingStopped
        };
      },
      restartPrimarySensor: function () {
        streamingStopped = false;
        relSensor = null;
        relSensorGotReading = false;
        doeAttached = false;
        startPrimaryOrientationSensor();
      },
      getSensorSource: function () { return sensorSource; },
      tapXrCal: function () { handleXrCalTap(); },
      simulateXrFrame: function (opts) {
        opts = opts || {};
        streamingStopped = false;
        xrState.active = true;
        sensorSource = "webxr";
        if (typeof opts.showMarkersInAr === "boolean") xrState.showMarkersInAr = opts.showMarkersInAr;
        if (opts.tip) xrState.latestTipLocal = opts.tip.slice();
        if (opts.negBeam) xrState.latestNegBeamLocal = opts.negBeam.slice();
        if (opts.tipInTag) xrState.latestTipInTag = opts.tipInTag.slice();
        if (typeof opts.tagTracked === "boolean") xrState.latestTagTracked = opts.tagTracked;
        if (opts.q) quat = opts.q.slice();
        if (opts.asis) xrState.tap1Asis = opts.asis.slice();
        if (opts.pubis) xrState.tap2Pubis = opts.pubis.slice();
        if (opts.antHint) xrState.antHint = opts.antHint.slice();
        if (opts.asisInTag) xrState.asisInTag = opts.asisInTag.slice();
        if (opts.payload) {
          xrState.activePayload = opts.payload;
        } else {
          var simMode = opts.mode || (xrState.latestTagTracked ? "waist_tag" : "asis_pubis");
          xrState.activePayload = {
            mode: simMode,
            tip: (simMode === "waist_tag" ? xrState.latestTipInTag : xrState.latestTipLocal) || [0, 0, -0.35],
            q: quat.slice(),
            asis: (simMode === "waist_tag" ? xrState.asisInTag : xrState.tap1Asis),
            pubis: xrState.tap2Pubis,
            antHint: xrState.antHint,
            tagTracked: !!xrState.latestTagTracked,
            depthProvenance: simMode === "waist_tag" ? "webxr_image_tracking" : "webxr_vio_pose"
          };
        }
        shellEl.classList.add("xr-active");
        arHudPanel.hidden = false;
        syncArMarkerVisibility();
        emitPacket(true);
      },
      setArMarkersVisible: function (v) { xrState.showMarkersInAr = !!v; syncArMarkerVisibility(); },
      stopXrSim: function () { updateXrUiState(false); },
      getCalGuide: function () {
        return Object.assign({}, calGuide, {
          calStep: xrState.calStep,
          btnText: arCalBtn.textContent,
          posText: arPosGuide ? arPosGuide.textContent : ""
        });
      },
      simulateHostCalGuide: function (g) { applyHostCalGuide(g); },
      getState: function () {
        return {
          room: room,
          sessionId: sessionId,
          protocolVersion: PROTOCOL_VERSION,
          grip: grip,
          clutch: clutch,
          tareSeq: tareSeq,
          freeze: freeze,
          locked: touchLocked,
          wakeLocked: wakeLocked || noSleepActive,
          brightBoost: brightBoost,
          sensorSource: sensorSource,
          xrActive: xrState.active,
          showMarkersInAr: !!xrState.showMarkersInAr,
          markerStageHidden: !!markerStage.hidden,
          xrMode: xrState.activePayload ? xrState.activePayload.mode : null,
          seq: seq,
          linked: !!(rtcConn && rtcConn.open) || serverRelayAvailable,
          streamingStopped: streamingStopped,
          rttMs: lastRttMs,
          clockOffsetMs: clockOffsetMs,
          q: [quat[0], quat[1], quat[2], quat[3]]
        };
      }
    };
  })();
  </script>
</body>
</html>
"""

html_out = (
    HTML_TEMPLATE
    .replace("__DUAL_MARKER_SVG__", DUAL_MARKER_SVG)
    .replace("__SB_PROTOCOL_MIN__", protocol_js)
    .replace("__JSQR_MIN__", jsqr_js)
    .replace("__PEERJS_MIN__", peerjs_js)
)

for base_name in ("sonobody", "sonopelvis"):
    pub_out = ROOT / "public" / f"{base_name}_phone_probe.html"
    pub_out.write_text(html_out, encoding="utf-8")
    print(f"wrote {pub_out} ({pub_out.stat().st_size / 1024:.1f} KB)")

    pub_zip = ROOT / "public" / f"{base_name}_phone_https_drop.zip"
    with zipfile.ZipFile(pub_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", html_out.encode("utf-8"))
    print(f"wrote {pub_zip} ({pub_zip.stat().st_size / 1024:.1f} KB)")

if len(sys.argv) > 1:
    extra = Path(sys.argv[1])
    extra.write_text(html_out, encoding="utf-8")
    print(f"wrote {extra} ({extra.stat().st_size / 1024:.1f} KB)")
    extra_zip = extra.with_name("sonobody_phone_https_drop.zip")
    with zipfile.ZipFile(extra_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", html_out.encode("utf-8"))
    print(f"wrote {extra_zip} ({extra_zip.stat().st_size / 1024:.1f} KB)")
