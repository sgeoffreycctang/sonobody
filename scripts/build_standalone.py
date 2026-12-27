#!/usr/bin/env python3
"""Build a single self-contained Whole-Body offline HTML file (dist/sonobody.html).

Usage:
  python3 scripts/build_standalone.py [out.html] [--dist-dir dist] [--out dist/sonobody.html] [--skip-vite]

Runs `vite build` (unless --skip-vite), then inlines JS bundles, CSS, and
gzip-compressed base64 GLB + compacted JSON manifests for all whole-body pods
while verifying the output stays strictly under the 85 MB standalone budget and
no un-inlined local assets remain.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

POD_FILES = {
    "shell": ("body_shell_manifest.json", "body_shell.glb"),
    "head_face": ("head_face_v1_manifest.json", "head_face_v1.glb"),
    "neck_bp": ("neck_bp_v1_manifest.json", "neck_bp_v1.glb"),
    "thorax_abd": ("thorax_abd_v1_manifest.json", "thorax_abd_v1.glb"),
    "spine_pain": ("spine_pain_v1_manifest.json", "spine_pain_v1.glb"),
    "hip": ("hip_v2_manifest.json", "hip_v2.glb"),
    "lower_limb": ("lower_limb_v1_manifest.json", "lower_limb_v1.glb"),
    "upper_limb": ("upper_limb_v1_manifest.json", "upper_limb_v1.glb"),
}


def run_vite_build(root: Path, dist_dir: Path) -> None:
    local_vite = root / "node_modules" / ".bin" / "vite"
    if local_vite.is_file():
        cmd = [str(local_vite), "build", "--outDir", str(dist_dir)]
    else:
        npx = shutil.which("npx")
        if not npx:
            raise RuntimeError("Neither local node_modules/.bin/vite nor npx was found on PATH.")
        cmd = [npx, "vite", "build", "--outDir", str(dist_dir)]
    subprocess.run(cmd, cwd=root, check=True)


def assert_no_uninlined_local_assets(html: str) -> None:
    assert 'src="./assets' not in html and 'href="./assets' not in html, "Un-inlined ./assets reference remains in standalone HTML"
    assert 'src="/assets' not in html and 'href="/assets' not in html, "Un-inlined /assets reference remains in standalone HTML"
    local_script = re.search(r'<script[^>]+src=["\'](?!data:|https?://)[^"\']+["\']', html, flags=re.IGNORECASE)
    assert local_script is None, f"Un-inlined external <script> tag remains: {local_script.group(0)}"
    local_css = re.search(r'<link[^>]+rel=["\']stylesheet["\'][^>]+href=["\'](?!data:|https?://)[^"\']+["\']', html, flags=re.IGNORECASE)
    assert local_css is None, f"Un-inlined stylesheet <link> tag remains: {local_css.group(0)}"


def build_standalone_html(
    dist_dir: Path,
    models_dir: Path,
    out_path: Path,
    max_mb: float = 85.0,
) -> Path:
    index_path = dist_dir / "index.html"
    if not index_path.is_file():
        raise FileNotFoundError(f"Built entry HTML not found: {index_path}")
    html = index_path.read_text(encoding="utf-8")

    def resolve_dist_rel(ref: str) -> Path:
        clean = ref.lstrip("./")
        p = (dist_dir / clean).resolve()
        if not p.is_relative_to(dist_dir.resolve()) or not p.is_file():
            raise FileNotFoundError(f"Referenced dist asset not found: {ref} -> {p}")
        return p

    def inline_js(m: re.Match[str]) -> str:
        src = m.group(1)
        js = resolve_dist_rel(src).read_text(encoding="utf-8")
        js = re.sub(r"</(script)", r"<\/\1", js, flags=re.IGNORECASE)
        return f'<script type="module">{js}</script>'

    def inline_css(m: re.Match[str]) -> str:
        href = m.group(1)
        css = resolve_dist_rel(href).read_text(encoding="utf-8")
        css = re.sub(r"</(style)", r"<\/\1", css, flags=re.IGNORECASE)
        return f"<style>{css}</style>"

    manifests = {}
    glbs_gz_b64 = {}
    gz_total = 0
    raw_glb_total = 0

    for key, (man_f, glb_f) in POD_FILES.items():
        man_path = models_dir / man_f
        glb_path = models_dir / glb_f
        if not man_path.is_file() or not glb_path.is_file():
            raise FileNotFoundError(f"Missing pod model/manifest for {key}: {man_path}, {glb_path}")
        manifests[key] = json.loads(man_path.read_text(encoding="utf-8"))
        glb_bytes = glb_path.read_bytes()
        raw_glb_total += len(glb_bytes)
        gz = gzip.compress(glb_bytes, compresslevel=9, mtime=0)
        gz_total += len(gz)
        glbs_gz_b64[key] = base64.b64encode(gz).decode("ascii")

    bundle: dict[str, object] = {"manifests": manifests, "glbsGzB64": glbs_gz_b64}
    companion_path = models_dir.parent / "sonobody_phone_probe.html"
    companion_gz_bytes = 0
    if companion_path.is_file():
        comp_bytes = companion_path.read_bytes()
        comp_gz = gzip.compress(comp_bytes, compresslevel=9, mtime=0)
        companion_gz_bytes = len(comp_gz)
        bundle["companionHtmlGzB64"] = base64.b64encode(comp_gz).decode("ascii")
    curves_path = models_dir / "neurovascular_curves_v5.json"
    curves_gz_bytes = 0
    if curves_path.is_file():
        curves_bytes = curves_path.read_bytes()
        curves_gz = gzip.compress(curves_bytes, compresslevel=9, mtime=0)
        curves_gz_bytes = len(curves_gz)
        bundle["neurovascularCurvesGzB64"] = base64.b64encode(curves_gz).decode("ascii")
    serve_py_path = models_dir.parent.parent / "serve_https.py"
    if not serve_py_path.is_file():
        serve_py_path = ROOT / "serve_https.py"
    serve_py_gz_bytes = 0
    if serve_py_path.is_file():
        serve_bytes = serve_py_path.read_bytes()
        serve_gz = gzip.compress(serve_bytes, compresslevel=9, mtime=0)
        serve_py_gz_bytes = len(serve_gz)
        bundle["serveHttpsPyGzB64"] = base64.b64encode(serve_gz).decode("ascii")
    safe_bundle = json.dumps(bundle, separators=(",", ":")).replace("</script", "<\\/script")
    data = f"<script>window.__SB_BUNDLE={safe_bundle};</script>"
    if "</head>\n<body>" in html:
        html = html.replace("</head>\n<body>", "</head>\n<body>\n" + data, 1)
    elif "<body>" in html:
        html = html.replace("<body>", "<body>\n" + data, 1)
    else:
        raise RuntimeError("Could not locate <body> tag in dist/index.html")

    html = re.sub(r'<script[^>]+type=["\']module["\'][^>]+src=["\']([^"\']+)["\'][^>]*></script>', inline_js, html)
    html = re.sub(r'<link[^>]+rel=["\']stylesheet["\'][^>]+href=["\']([^"\']+)["\'][^>]*>', inline_css, html)
    # Also handle href before rel="stylesheet" if Vite emits it in any order
    html = re.sub(r'<link[^>]+href=["\']([^"\']+)["\'][^>]+rel=["\']stylesheet["\'][^>]*>', inline_css, html)

    assert_no_uninlined_local_assets(html)

    dist_out = dist_dir / "sonobody.html"
    dist_out.parent.mkdir(parents=True, exist_ok=True)
    dist_out.write_text(html, encoding="utf-8")
    if out_path.resolve() != dist_out.resolve():
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html, encoding="utf-8")

    size_bytes = out_path.stat().st_size
    size_mb = size_bytes / 1e6
    assert size_mb < max_mb, f"Standalone HTML {size_mb:.2f} MB exceeds {max_mb:.2f} MB budget"
    comp_note = f", companion_gz={companion_gz_bytes / 1e6:.2f} MB" if companion_gz_bytes else ""
    curves_note = f", curves_gz={curves_gz_bytes / 1e6:.2f} MB" if curves_gz_bytes else ""
    py_note = f", serve_py_gz={serve_py_gz_bytes / 1e3:.1f} KB" if serve_py_gz_bytes else ""
    print(
        f"wrote {out_path} {size_mb:.2f} MB "
        f"(raw_glb={raw_glb_total / 1e6:.2f} MB, glb_gz={gz_total / 1e6:.2f} MB{comp_note}{curves_note}{py_note}, budget<{max_mb:.1f} MB)"
    )
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build standalone offline dist/sonobody.html")
    parser.add_argument("out_pos", nargs="?", type=Path, default=None, help="Optional output HTML path")
    parser.add_argument("--out", type=Path, default=None, help="Output HTML path (default: <dist-dir>/sonobody.html)")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory when writing sonobody.html")
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist", help="Vite build dist directory")
    parser.add_argument("--models-dir", type=Path, default=ROOT / "public" / "models", help="Models directory")
    parser.add_argument("--skip-vite", action="store_true", help="Reuse existing --dist-dir without invoking vite build")
    parser.add_argument("--max-mb", type=float, default=85.0, help="Maximum allowed standalone HTML size in MB (default: 85.0)")
    args = parser.parse_args()

    dist_dir = args.dist_dir.resolve()
    if args.out is not None:
        out_path = args.out
    elif args.out_pos is not None:
        out_path = args.out_pos
    elif args.out_dir is not None:
        out_path = args.out_dir / "sonobody.html"
    else:
        out_path = dist_dir / "sonobody.html"

    if not args.skip_vite:
        run_vite_build(ROOT, dist_dir)

    build_standalone_html(
        dist_dir=dist_dir,
        models_dir=args.models_dir.resolve(),
        out_path=out_path,
        max_mb=args.max_mb,
    )


if __name__ == "__main__":
    main()
