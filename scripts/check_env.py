#!/usr/bin/env python3
"""Verify portable SonoBody v4.0 build, serving, and QA environment dependencies.

Checks required tools:
  - Node.js, Vite, TypeScript, Rolldown, gltfpack
  - Python 3, OpenSSL, Playwright (+ Chromium binary)
And optional anatomy pipeline tools:
  - Blender, Z-Anatomy Startup.blend, numpy/scipy/Pillow

Usage:
  python3 scripts/check_env.py [--json] [--strict] [--blend-path /path/to/Startup.blend]
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


ROOT = Path(__file__).resolve().parent.parent


def run_cmd_line(cmd: List[str], cwd: Optional[Path] = None, timeout: float = 15.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd or ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        out = (proc.stdout or "").strip() or (proc.stderr or "").strip()
        first_line = out.splitlines()[0].strip() if out else ""
        return proc.returncode, first_line
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)


def resolve_node_tool(name: str) -> Optional[List[str]]:
    local_bin = ROOT / "node_modules" / ".bin" / name
    if local_bin.is_file():
        return [str(local_bin)]
    which_bin = shutil.which(name)
    if which_bin:
        return [which_bin]
    npx_bin = shutil.which("npx")
    if npx_bin:
        return [npx_bin, "--no-install", name]
    return None


def find_startup_blend(cli_blend_path: Optional[Path]) -> Optional[Path]:
    candidates: List[Path] = []
    if cli_blend_path is not None:
        candidates.append(cli_blend_path)
    env_blend = os.environ.get("Z_ANATOMY_BLEND") or os.environ.get("SONOBODY_BLEND_PATH")
    if env_blend:
        candidates.append(Path(env_blend))
    candidates.extend(
        [
            ROOT / ".cache" / "z_anatomy" / "Z-Anatomy" / "Startup.blend",
            ROOT / "assets" / "Startup.blend",
            ROOT / "Startup.blend",
        ]
    )
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def check_python_module(py_exe: str, mod: str) -> tuple[bool, str]:
    if Path(py_exe).resolve() == Path(sys.executable).resolve():
        try:
            m = importlib.import_module(mod)
            ver = getattr(m, "__version__", "installed")
            return True, str(ver)
        except Exception as exc:
            return False, str(exc)
    rc, out = run_cmd_line(
        [py_exe, "-c", f"import {mod}; print(getattr({mod}, '__version__', 'installed'))"]
    )
    return rc == 0, out


def gather_checks(
    blend_path: Optional[Path] = None,
    analysis_python: Optional[str] = None,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []

    def add(name: str, required: bool, ok: bool, detail: str, path: Optional[str] = None) -> None:
        results.append(
            {
                "name": name,
                "required": required,
                "ok": ok,
                "detail": detail,
                "path": path,
            }
        )

    # 1. Node.js
    node_bin = shutil.which("node")
    if node_bin:
        rc, ver = run_cmd_line([node_bin, "--version"])
        major = 0
        if ver.startswith("v"):
            try:
                major = int(ver[1:].split(".")[0])
            except ValueError:
                major = 0
        add("node", True, rc == 0 and major >= 18, ver or "unknown", node_bin)
    else:
        add("node", True, False, "node not found on PATH")

    # 2. Vite
    vite_cmd = resolve_node_tool("vite")
    if vite_cmd:
        rc, ver = run_cmd_line(vite_cmd + ["--version"])
        add("vite", True, rc == 0, ver or "vite check failed", vite_cmd[0])
    else:
        add("vite", True, False, "vite not found (run npm ci / npm install)")

    # 3. TypeScript
    tsc_cmd = resolve_node_tool("tsc")
    if tsc_cmd:
        rc, ver = run_cmd_line(tsc_cmd + ["--version"])
        add("typescript", True, rc == 0, ver or "tsc check failed", tsc_cmd[0])
    else:
        add("typescript", True, False, "tsc not found (run npm ci / npm install)")

    # 4. Rolldown (companion protocol bundler)
    rolldown_cmd = resolve_node_tool("rolldown")
    if rolldown_cmd:
        rc, ver = run_cmd_line(rolldown_cmd + ["--version"])
        add("rolldown", True, rc == 0, ver or "rolldown check failed", rolldown_cmd[0])
    else:
        add("rolldown", True, False, "rolldown not found")

    # 5. gltfpack
    gltf_cmd = resolve_node_tool("gltfpack")
    if gltf_cmd:
        rc, ver = run_cmd_line(gltf_cmd)
        ok = "gltfpack" in ver.lower() or rc == 0
        add("gltfpack", True, ok, ver or "gltfpack available", gltf_cmd[0])
    else:
        add("gltfpack", True, False, "gltfpack not found")

    # 6. Python
    py_ver = platform.python_version()
    add("python", True, sys.version_info >= (3, 10), f"Python {py_ver}", sys.executable)

    # 7. OpenSSL
    ssl_bin = shutil.which("openssl")
    if ssl_bin:
        rc, ver = run_cmd_line([ssl_bin, "version"])
        add("openssl", True, rc == 0, ver or "openssl error", ssl_bin)
    else:
        add("openssl", True, False, "openssl CLI not found on PATH")

    # 8. Playwright + Chromium binary
    pw_ok, pw_ver = check_python_module(sys.executable, "playwright")
    if pw_ok:
        chromium_exe = ""
        chromium_exists = False
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                chromium_exe = pw.chromium.executable_path or ""
                chromium_exists = bool(chromium_exe and Path(chromium_exe).exists())
        except Exception as exc:
            chromium_exe = str(exc)
        add(
            "playwright",
            True,
            chromium_exists,
            f"playwright {pw_ver}; chromium={'found' if chromium_exists else 'missing'} ({chromium_exe})",
            chromium_exe or None,
        )
    else:
        add("playwright", True, False, f"playwright Python package missing: {pw_ver}")

    # 9. Python imaging / QA analysis deps
    ana_py = analysis_python or os.environ.get("SONOBODY_ANALYSIS_PYTHON") or sys.executable
    pil_ok, pil_ver = check_python_module(ana_py, "PIL")
    np_ok, np_ver = check_python_module(ana_py, "numpy")
    sp_ok, sp_ver = check_python_module(ana_py, "scipy")
    add(
        "python_qa_analysis",
        False,
        pil_ok and np_ok and sp_ok,
        f"PIL={pil_ver if pil_ok else 'missing'}, numpy={np_ver if np_ok else 'missing'}, scipy={sp_ver if sp_ok else 'missing'} "
        f"({'native' if (pil_ok and np_ok and sp_ok) else 'pure-Python fallback active' if pil_ok else 'incomplete'})",
        ana_py,
    )

    # 10. Optional Blender & Z-Anatomy Startup.blend
    blender_bin = shutil.which("blender")
    if blender_bin:
        rc, ver = run_cmd_line([blender_bin, "--version"])
        add("blender", False, rc == 0, ver or "blender detected", blender_bin)
    else:
        add("blender", False, False, "not installed (only needed when re-extracting Z-Anatomy GLBs)")

    blend_file = find_startup_blend(blend_path)
    if blend_file:
        add("startup_blend", False, True, f"found ({blend_file.stat().st_size / 1e6:.1f} MB)", str(blend_file))
    else:
        add("startup_blend", False, False, "not present (set Z_ANATOMY_BLEND or --blend-path if rebuilding raw GLBs)")

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Check SonoBody v4.0 build and QA toolchain")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    parser.add_argument("--strict", action="store_true", help="Fail if optional tools (Blender / Startup.blend / scipy) are missing")
    parser.add_argument("--blend-path", type=Path, default=None, help="Optional path to Z-Anatomy Startup.blend")
    parser.add_argument("--analysis-python", type=str, default=None, help="Optional Python executable for QA analysis modules")
    args = parser.parse_args()

    checks = gather_checks(blend_path=args.blend_path, analysis_python=args.analysis_python)
    req_ok = all(c["ok"] for c in checks if c["required"])
    all_ok = all(c["ok"] for c in checks)
    passed = all_ok if args.strict else req_ok

    if args.json:
        print(json.dumps({"ok": passed, "requiredOk": req_ok, "allOk": all_ok, "checks": checks}, indent=2))
    else:
        print(f"SonoBody Environment Check ({ROOT})")
        for c in checks:
            tag = "REQ" if c["required"] else "OPT"
            icon = "PASS" if c["ok"] else ("FAIL" if c["required"] else "WARN")
            path_note = f" [{c['path']}]" if c["path"] else ""
            print(f"  [{icon:4s}] ({tag}) {c['name']:18s}: {c['detail']}{path_note}")
        print(f"Summary: {'READY' if passed else 'MISSING REQUIRED TOOLS'}")

    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
