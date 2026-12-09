"""Headless screenshots of SonoPelvis v2 (SwiftShader WebGL2).

usage: python3 scripts/shot.py [url] [outdir] [modes...]
Writes full.png, us_<mode>.png, v3d.png, state.json and console.log into outdir.
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

url = sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:5174/'
out = Path(sys.argv[2] if len(sys.argv) > 2 else 'shots')
modes = sys.argv[3:] or ['SONO', 'ANATOMY', 'OVERLAY', 'SPLIT']
out.mkdir(parents=True, exist_ok=True)
logs = []
T = 900000


def frames(pg):
    return pg.evaluate('window.__SP_FRAMES || 0')


def wait_frame(pg, n0):
    pg.wait_for_function(f'(window.__SP_FRAMES || 0) > {n0}', timeout=T, polling=500)


with sync_playwright() as p:
    b = p.chromium.launch(args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
                                '--ignore-gpu-blocklist', '--enable-webgl'])
    pg = b.new_page(viewport={'width': 1600, 'height': 900})
    pg.set_default_timeout(T)
    pg.on('console', lambda m: logs.append(f'[{m.type}] {m.text}'))
    pg.on('pageerror', lambda e: logs.append(f'[pageerror] {e}'))
    reqs = []
    pg.on('request', lambda r: reqs.append(r.url))
    t0 = time.time()
    pg.goto(url, wait_until='load', timeout=T)
    pg.wait_for_function('(window.__SP_FRAMES || 0) >= 1', timeout=T, polling=1000)
    logs.append(f'[timing] first frame after {time.time() - t0:.1f}s  sim={pg.evaluate("window.__SP_T_SIM")}ms')
    t1 = time.time()
    pg.screenshot(path=str(out / 'full.png'), timeout=T)
    logs.append(f'[timing] screenshot {time.time() - t1:.1f}s')
    try:
        for k, v in sorted(pg.evaluate('window.__spStats()').items()):
            logs.append(f'[stats] {k:22s} {v}')
    except Exception as e:
        logs.append(f'[stats] failed {e}')
    pg.locator('#view3d').screenshot(path=str(out / 'v3d.png'), timeout=T)
    for m in modes:
        n0 = frames(pg)
        pg.locator('#modes button', has_text=m).first.click()
        wait_frame(pg, n0)
        pg.locator('#viewUS').screenshot(path=str(out / f'us_{m.lower()}.png'), timeout=T)
    state = pg.evaluate('window.__SP_STATE')
    (out / 'state.json').write_text(json.dumps(state, indent=1))
    ext = [r for r in reqs if not (r.startswith('http://localhost') or r.startswith('file:') or r.startswith('data:') or r.startswith('blob:'))]
    logs.append(f'[external requests] {ext}')
    logs.append(f'[timing] total {time.time() - t0:.1f}s')
    b.close()
(out / 'console.log').write_text('\n'.join(logs))
print('\n'.join(logs[-40:]))
