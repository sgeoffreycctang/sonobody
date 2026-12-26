#!/usr/bin/env python3
"""Generate trustworthy SHA-256 asset manifest (public/asset_manifest.json) for SonoBody v4.0.

Computes SHA-256 digests and byte sizes for:
  - index.html (built dist/index.html when dist/ exists, else root index.html)
  - dist/assets/* (when built)
  - public/sonobody_phone_probe.html
  - public/models/*.glb and *_manifest.json
  - anatomical_graph_v4.json (if present)
  - public/mediapipe/* (marked optional=True, precache=False)

Usage:
  python3 scripts/generate_asset_manifest.py [--dist-dir dist] [--out public/asset_manifest.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def git_info(root: Path) -> tuple[str, bool]:
    commit = "unknown"
    dirty = False
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            commit = r.stdout.strip()
        s = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if s.returncode == 0:
            dirty = bool(s.stdout.strip())
    except OSError:
        pass
    return commit, dirty


def read_package_version(root: Path) -> str:
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            if isinstance(data.get("version"), str) and data["version"].strip():
                return data["version"].strip()
        except (OSError, json.JSONDecodeError):
            pass
    return "6.2.0"


def build_manifest(
    root: Path,
    public_dir: Path,
    dist_dir: Path,
    version: Optional[str] = None,
    skip_dist: bool = False,
    deterministic: bool = False,
) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()

    def add_entry(
        file_path: Path,
        url: Optional[str],
        category: str,
        precache: bool,
        optional: bool = False,
    ) -> None:
        if not file_path.is_file():
            return
        try:
            rel = file_path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = file_path.as_posix()
        if rel in seen_paths:
            return
        seen_paths.add(rel)
        digest, size = sha256_file(file_path)
        item: Dict[str, Any] = {
            "path": rel,
            "category": category,
            "precache": precache,
            "optional": optional,
            "sha256": digest,
            "size": size,
        }
        if url is not None:
            item["url"] = url
        entries.append(item)

    dist_built = (not skip_dist) and (dist_dir / "index.html").is_file() and (dist_dir / "assets").is_dir()

    # 1. Entry HTML & built JS/CSS assets (or root index.html + core source hashes if unbuilt)
    if dist_built:
        add_entry(dist_dir / "index.html", "./index.html", "core", precache=True)
        for asset in sorted((dist_dir / "assets").iterdir()):
            if asset.is_file():
                add_entry(asset, f"./assets/{asset.name}", "dist_asset", precache=True)
    else:
        add_entry(root / "index.html", "./index.html", "core", precache=True)

    # 2. Companion HTML
    add_entry(public_dir / "sonobody_phone_probe.html", "./sonobody_phone_probe.html", "companion", precache=True)

    # 3. 3D Models (.glb) and model manifests (*_manifest.json)
    models_dir = public_dir / "models"
    if models_dir.is_dir():
        for p in sorted(models_dir.iterdir()):
            if not p.is_file():
                continue
            if p.suffix == ".glb":
                add_entry(p, f"./models/{p.name}", "model", precache=True)
            elif p.name.endswith("_manifest.json") and p.name != "presets_manifest.json":
                add_entry(p, f"./models/{p.name}", "manifest", precache=True)

    # 4. Anatomical graph v4 (if generated in public/, public/models/, src/education/, or dist/)
    graph_candidates = [
        (public_dir / "anatomical_graph_v4.json", "./anatomical_graph_v4.json", True),
        (models_dir / "anatomical_graph_v4.json", "./models/anatomical_graph_v4.json", False),
        (root / "src" / "education" / "anatomical_graph_v4.json", None, False),
        (dist_dir / "anatomical_graph_v4.json", "./anatomical_graph_v4.json", True),
    ]
    for g_path, g_url, g_precache in graph_candidates:
        if g_path.is_file():
            add_entry(g_path, g_url, "graph", precache=g_precache)
            break

    # 5. Education presets manifest (source metadata) & v5 local neurovascular curves
    presets_man = root / "src" / "education" / "presets_manifest.json"
    if presets_man.is_file():
        add_entry(presets_man, None, "manifest", precache=False)
    curves_v5 = models_dir / "neurovascular_curves_v5.json"
    if curves_v5.is_file():
        add_entry(curves_v5, "./models/neurovascular_curves_v5.json", "curves", precache=True)

    # 6. MediaPipe runtime assets (large optional webcam-vision WASM/model files)
    mediapipe_dir = public_dir / "mediapipe"
    if mediapipe_dir.is_dir():
        for p in sorted(mediapipe_dir.iterdir()):
            if p.is_file():
                add_entry(p, f"./mediapipe/{p.name}", "mediapipe", precache=False, optional=True)

    entries.sort(key=lambda item: (item["category"], item["path"]))

    rev_input = json.dumps(
        [[e["path"], e["sha256"], e["size"]] for e in entries],
        separators=(",", ":"),
    ).encode("utf-8")
    manifest_revision = hashlib.sha256(rev_input).hexdigest()[:12]

    commit, dirty = git_info(root)
    pkg_version = version or read_package_version(root)
    total_bytes = sum(e["size"] for e in entries)
    precache_bytes = sum(e["size"] for e in entries if e["precache"])

    manifest: Dict[str, Any] = {
        "schemaVersion": "4.0.0",
        "version": pkg_version,
        "manifestRevision": manifest_revision,
        "gitCommit": commit,
        "gitDirty": dirty,
        "generatedAt": "1970-01-01T00:00:00Z" if deterministic else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "distBuilt": dist_built,
        "totalBytes": total_bytes,
        "precacheBytes": precache_bytes,
        "files": entries,
    }
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SonoBody public/asset_manifest.json")
    parser.add_argument("--out", type=Path, default=ROOT / "public" / "asset_manifest.json", help="Output JSON path")
    parser.add_argument("--public-dir", type=Path, default=ROOT / "public", help="Public assets directory")
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist", help="Built dist directory")
    parser.add_argument("--version", type=str, default=None, help="Override version string")
    parser.add_argument("--skip-dist", action="store_true", help="Do not include dist/index.html and dist/assets/*")
    parser.add_argument("--no-sync-dist", action="store_true", help="Do not mirror manifest into dist/asset_manifest.json")
    parser.add_argument("--deterministic", action="store_true", help="Use fixed generatedAt timestamp")
    args = parser.parse_args()

    manifest = build_manifest(
        root=ROOT,
        public_dir=args.public_dir,
        dist_dir=args.dist_dir,
        version=args.version,
        skip_dist=args.skip_dist,
        deterministic=args.deterministic,
    )
    rendered = json.dumps(manifest, indent=2) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8")

    if not args.no_sync_dist and args.dist_dir.is_dir():
        dist_manifest = args.dist_dir / "asset_manifest.json"
        if dist_manifest.resolve() != args.out.resolve():
            dist_manifest.write_text(rendered, encoding="utf-8")

    print(
        f"wrote {args.out} ({len(manifest['files'])} files, "
        f"precache={manifest['precacheBytes'] / 1e6:.2f} MB, "
        f"total={manifest['totalBytes'] / 1e6:.2f} MB, rev={manifest['manifestRevision']})"
    )


if __name__ == "__main__":
    main()
