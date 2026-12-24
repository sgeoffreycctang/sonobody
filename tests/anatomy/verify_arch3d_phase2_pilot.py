#!/usr/bin/env python3
"""ARCH-3D Phase 2 pilot verification gate (static + optional live Playwright --browser-stage).

Static checks (/home/antigravity/.venv-sp/bin/python tests/anatomy/verify_arch3d_phase2_pilot.py):
  - 0 CC-BY-NC leaks across provenance.json, rights_register.json & source_audit_all_objects.json (132/132 blocked)
  - 0.0% dropped FL material flags (arch3d_phase2_audit.json)
  - Landmark Hausdorff drift <= 0.35 mm vs un-decimated Startup.blend
  - 0 disconnected nerve/ramus stubs in anatomical_graph_v4.json for neck_bp + upper_limb
  - GLB node.extras & mesh.extras round-trip parity post gltfpack -ke with *_manifest.json

Browser sweep (system python3 tests/anatomy/verify_arch3d_phase2_pilot.py --browser-stage):
  - Sweeps isb -> scb -> ccb -> axb -> elbow_median -> wrist_carpal + seam bridge pose spanning neck_bp <-> upper_limb
  - Confirms getActivePods() contains both 'neck_bp' and 'upper_limb' at the seam
  - Asserts 0 console/page errors and continuous non-zero anatomy across the seam
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import re
import struct
import sys
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
PIPE_DIR = ROOT / 'pipeline'
MODELS_DIR = ROOT / 'public' / 'models'
CACHE_DIR = ROOT / '.cache'

NC_BLOCKED_RE = re.compile(
    r'(kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|'
    r'bony\s+labyrinth|membranous\s+labyrinth|inner\s+ear)',
    re.I,
)
EXPECTED_EXTRAS_KEYS = (
    'id', 'masterId', 'category', 'primitiveType', 'vesselKind',
    'sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId',
)


def read_glb_json(glb_path: Path) -> dict[str, Any]:
    with glb_path.open('rb') as f:
        magic, version, _ = struct.unpack('<4sII', f.read(12))
        assert magic == b'glTF' and version == 2, f'Bad GLB header: {glb_path}'
        clen, ctype = struct.unpack('<II', f.read(8))
        assert ctype == 0x4E4F534A, f'Missing JSON chunk in {glb_path}'
        return json.loads(f.read(clen))


def run_static_checks() -> list[str]:
    errors: list[str] = []

    # 1. Source audit NC compliance (132/132 blocked)
    sa_path = CACHE_DIR / 'source_audit_all_objects.json'
    if sa_path.exists():
        sa = json.loads(sa_path.read_text())
        if sa.get('ncBlockedCount', 0) != 132:
            errors.append(f'source_audit_all_objects ncBlockedCount={sa.get("ncBlockedCount")} != 132')
        if sa.get('unexpectedLicenseHits'):
            errors.append(f'Unexpected NC license hits in Startup.blend: {sa["unexpectedLicenseHits"][:3]}')
        print(f'[phase2_static] Startup.blend audit: total={sa["totalObjects"]} nonempty={sa["nonEmptyMeshOrCurve"]} ncBlocked={sa["ncBlockedCount"]}/132')
    else:
        errors.append('Missing .cache/source_audit_all_objects.json')

    # 2. Provenance & rights_register 0 NC leaks
    prov = json.loads((PIPE_DIR / 'provenance.json').read_text())
    nc_prov = 0
    for s in prov.get('structures', []):
        for nm in [s.get('zAnatomyObject') or ''] + list(s.get('srcObjects') or []):
            if NC_BLOCKED_RE.search(str(nm)):
                nc_prov += 1
                errors.append(f'CC-BY-NC leak in provenance.json: {s.get("region")}:{s.get("id")} ({nm})')
        if not s.get('license'):
            errors.append(f'Missing license field in provenance.json: {s.get("region")}:{s.get("id")}')

    rr_path = PIPE_DIR / 'rights_register.json'
    nc_rr = 0
    if rr_path.exists():
        rr = json.loads(rr_path.read_text())
        for a in rr.get('assets', []):
            z_nm = str(a.get('zAnatomyObject') or '')
            if NC_BLOCKED_RE.search(z_nm):
                nc_rr += 1
                errors.append(f'CC-BY-NC leak in rights_register.json: {a.get("id")} ({z_nm})')
    print(f'[phase2_static] NC leaks: provenance={nc_prov}, rights_register={nc_rr}')

    # 3. arch3d_phase2_audit.json (dropped_fl_ratio == 0.0, Hausdorff <= 0.35 mm)
    aud_path = ROOT / 'tests' / 'anatomy' / 'arch3d_phase2_audit.json'
    if not aud_path.exists():
        errors.append('Missing tests/anatomy/arch3d_phase2_audit.json')
    else:
        aud = json.loads(aud_path.read_text())
        if aud.get('droppedFlRatio', 1.0) != 0.0:
            errors.append(f'droppedFlRatio={aud.get("droppedFlRatio")} != 0.0')
        max_hd = float(aud.get('maxLandmarkHausdorffMm', 999.0))
        if max_hd > 0.35:
            errors.append(f'maxLandmarkHausdorffMm={max_hd:.4f} > 0.35 mm')
        for rec in aud.get('landmarkBones', []):
            if rec['hausdorffMm'] > 0.35:
                errors.append(f'Landmark Hausdorff exceeded on {rec["pod"]}:{rec["sid"]} ({rec["hausdorffMm"]:.4f} mm)')
            if rec['finalVerts'] >= 65535:
                errors.append(f'Vertex limit exceeded on {rec["pod"]}:{rec["sid"]} ({rec["finalVerts"]})')
        print(f'[phase2_static] FL dropped_ratio={aud.get("droppedFlRatio")} | max_landmark_hausdorff={max_hd:.4f} mm ({len(aud.get("landmarkBones", []))} bones)')

    # 4. Graph disconnected nerve/ramus stubs for neck_bp + upper_limb
    graph = json.loads((MODELS_DIR / 'anatomical_graph_v4.json').read_text())
    disc_edges = [
        e for e in graph.get('edges', [])
        if e.get('region') in ('neck_bp', 'upper_limb')
        and e.get('expectedConnected')
        and not e.get('fovExit')
        and float(e.get('minSurfaceDistMm', 999.0)) >= 1.0
    ]
    for e in disc_edges:
        errors.append(f'Disconnected nerve/ramus stub: {e["id"]} ({e["minSurfaceDistMm"]} mm)')
    print(f'[phase2_static] Disconnected nerve/ramus stubs (neck_bp+upper_limb): {len(disc_edges)}')

    # 5. GLB node.extras & mesh.extras round-trip parity post gltfpack -ke
    for pod, stem in (
        ('head_face', 'head_face_v1'),
        ('neck_bp', 'neck_bp_v1'),
        ('thorax_abd', 'thorax_abd_v1'),
        ('spine_pain', 'spine_pain_v1'),
        ('hip', 'hip_v2'),
        ('lower_limb', 'lower_limb_v1'),
        ('upper_limb', 'upper_limb_v1'),
    ):
        man = json.loads((MODELS_DIR / f'{stem}_manifest.json').read_text())
        man_by_id = {s['id']: s for s in man['structures']}
        j = read_glb_json(MODELS_DIR / f'{stem}.glb')
        meshes = j.get('meshes', [])
        seen_ids = set()
        mismatches = 0
        for node in j.get('nodes', []):
            m_idx = node.get('mesh')
            if m_idx is None:
                continue
            sid = node.get('name') or (node.get('extras') or {}).get('id')
            if not sid or sid not in man_by_id:
                errors.append(f'{pod} GLB node missing from manifest: {sid}')
                mismatches += 1
                continue
            seen_ids.add(sid)
            m_entry = man_by_id[sid]
            n_ex = node.get('extras') or {}
            mesh_ex = meshes[m_idx].get('extras') or {}
            for k in EXPECTED_EXTRAS_KEYS:
                if k in m_entry:
                    if n_ex.get(k) != m_entry[k]:
                        errors.append(f'{pod}:{sid} node.extras[{k}]={n_ex.get(k)!r} != manifest {m_entry[k]!r}')
                        mismatches += 1
                    if mesh_ex.get(k) != m_entry[k]:
                        errors.append(f'{pod}:{sid} mesh.extras[{k}]={mesh_ex.get(k)!r} != manifest {m_entry[k]!r}')
                        mismatches += 1
        missing = sorted(set(man_by_id.keys()) - seen_ids)
        if missing:
            errors.append(f'{pod} GLB missing manifest structures: {missing[:5]}')
        print(f'[phase2_static] {pod} GLB -ke extras parity: {len(seen_ids)}/{len(man_by_id)} structs, mismatches={mismatches}')

    # 6. Shared cross-seam curves check (neck_bp <-> upper_limb)
    nc = json.loads((MODELS_DIR / 'neurovascular_curves_v5.json').read_text())
    nb_c = {s['id']: s for s in nc['pods']['neck_bp']['structures']}
    ul_c = {s['id']: s for s in nc['pods']['upper_limb']['structures']}
    shared_ids = sorted(set(nb_c.keys()) & set(ul_c.keys()))
    has_ell = sum(
        1 for sid in shared_ids
        if 'rMajorMm' in ul_c[sid]['splines'][0] and 'rMinorMm' in ul_c[sid]['splines'][0]
    )
    print(f'[phase2_static] Shared neck_bp<->upper_limb curves={len(shared_ids)} (elliptical={has_ell})')
    if has_ell < len(shared_ids):
        errors.append(f'Not all shared neck_bp<->upper_limb curves carry elliptical radii: {has_ell}/{len(shared_ids)}')

    return errors


def run_browser_sweep() -> list[str]:
    from playwright.sync_api import sync_playwright

    dist_dir = ROOT / 'dist'
    if not (dist_dir / 'index.html').is_file():
        return ['dist/index.html missing; run npm run build first']

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    handler = functools.partial(QuietHandler, directory=str(dist_dir))
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()

    errors: list[str] = []
    console_errs: list[str] = []
    page_errs: list[str] = []
    presets = [
        ('neck_bp', 'isb'),
        ('neck_bp', 'scb'),
        ('neck_bp', 'ccb'),
        ('neck_bp', 'axb'),
        ('upper_limb', 'elbow_median'),
        ('upper_limb', 'wrist_carpal'),
    ]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    '--use-gl=angle',
                    '--use-angle=swiftshader',
                    '--enable-unsafe-swiftshader',
                    '--ignore-gpu-blocklist',
                ],
            )
            for pod, pid in presets:
                page = browser.new_page(viewport={'width': 1280, 'height': 800})
                page.on('console', lambda m: console_errs.append(m.text) if m.type == 'error' else None)
                page.on('pageerror', lambda e: page_errs.append(str(e)))
                url = f'http://127.0.0.1:{port}/index.html?preset={pid}'
                page.goto(url, wait_until='domcontentloaded', timeout=45000)
                page.wait_for_function('() => window.__SP_APP && typeof window.__spStats === "function"', timeout=45000)
                page.wait_for_timeout(1600)
                st = page.evaluate('() => window.__spStats()')
                pods_act = page.evaluate('() => window.__SP_APP.getActivePods ? window.__SP_APP.getActivePods() : []')
                non_bg = [k for k in st.keys() if 'bg' not in k.lower()]
                print(f'[phase2_browser] {pod}:{pid:12s} activePods={pods_act} labels={len(non_bg)} sample={non_bg[:5]}', flush=True)
                if len(non_bg) == 0:
                    errors.append(f'{pod}:{pid} rendered 0 non-background structures')
                page.close()

            # Explicit cross-seam check spanning neck_bp <-> upper_limb (AXB seam corridor)
            pods_seam = []
            st_seam = {}
            for label_s, query_s in [('axb_slid20', 'preset=axb&pose=-20,0,0,0,0,0'), ('axb_center', 'preset=axb')]:
                page = browser.new_page(viewport={'width': 1280, 'height': 800})
                page.on('console', lambda m: console_errs.append(m.text) if m.type == 'error' else None)
                page.on('pageerror', lambda e: page_errs.append(str(e)))
                page.goto(f'http://127.0.0.1:{port}/index.html?{query_s}', wait_until='domcontentloaded', timeout=45000)
                page.wait_for_function('() => window.__SP_APP && typeof window.__spStats === "function"', timeout=45000)
                for _ in range(14):
                    page.wait_for_timeout(1500)
                    pods_seam = page.evaluate('() => window.__SP_APP.getActivePods ? window.__SP_APP.getActivePods() : []')
                    if 'neck_bp' in pods_seam and 'upper_limb' in pods_seam:
                        break
                st_seam = page.evaluate('() => window.__spStats()')
                print(f'[phase2_browser] SEAM {label_s} activePods={pods_seam} labels={list(st_seam.keys())[:8]}', flush=True)
                page.close()
                if 'neck_bp' in pods_seam and 'upper_limb' in pods_seam:
                    break
            if not ('neck_bp' in pods_seam and 'upper_limb' in pods_seam):
                errors.append(f'Cross-seam activePods did not include both neck_bp & upper_limb: {pods_seam}')
            if not any(k for k in st_seam.keys() if 'bg' not in k.lower()):
                errors.append('Cross-seam slice rendered 0 non-background structures')

            browser.close()
    finally:
        httpd.shutdown()

    if console_errs:
        errors.append(f'Console errors ({len(console_errs)}): {console_errs[:3]}')
    if page_errs:
        errors.append(f'Page errors ({len(page_errs)}): {page_errs[:3]}')
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--browser-stage', action='store_true', help='Run live Playwright cross-seam sweep')
    args = ap.parse_args()

    errs = run_browser_sweep() if args.browser_stage else run_static_checks()
    if errs:
        print('[verify_arch3d_phase2_pilot] FAILED:')
        for e in errs:
            print('  ERROR:', e)
        sys.exit(1)
    mode = 'BROWSER SWEEP' if args.browser_stage else 'STATIC CHECKS'
    print(f'[verify_arch3d_phase2_pilot] PASS ({mode})!')


if __name__ == '__main__':
    main()
