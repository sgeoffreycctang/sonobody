"""Render textbook-style 3D plates: python3 scripts/plate.py outdir view[:dissect] [view...]

Each view gets its own browser (avoids rAF throttling between pages); frame waits are bounded
so a stalled render loop can never hang the run.
"""
import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
views = sys.argv[2:] or ['ant']
ARGS = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']


def frames(pg):
    return pg.evaluate('window.__SP_FRAMES || 0')


def wait_frames(pg, target, limit):
    t0 = time.time()
    while frames(pg) < target and time.time() - t0 < limit:
        time.sleep(1)
    return frames(pg) >= target


with sync_playwright() as p:
    for v in views:
        name, _, lvl = v.partition(':')
        t0 = time.time()
        b = p.chromium.launch(args=ARGS)
        pg = b.new_page(viewport={'width': 1400, 'height': 1000})
        pg.set_default_timeout(600000)
        logs = []
        pg.on('console', lambda m: logs.append(m.text) if m.type in ('error', 'warning') else None)
        pg.on('pageerror', lambda e: logs.append('PAGEERR ' + str(e)))
        pg.goto(f'http://localhost:5174/?studio={name}&dissect={lvl or 0}', timeout=600000)
        ok1 = wait_frames(pg, 1, 600)
        time.sleep(1.5)
        n = frames(pg)
        pg.evaluate("window.dispatchEvent(new Event('resize'))")  # render loop idles when clean; force a fresh frame
        ok2 = wait_frames(pg, n + 1, 180)
        pg.screenshot(path=str(out / f'plate_{name}{lvl}.png'), timeout=600000)
        print(v, 'ok' if ok1 and ok2 else f'PARTIAL(first={ok1},fresh={ok2})', f'{time.time() - t0:.0f}s',
              [l for l in logs if 'GPU stall' not in l][:5], flush=True)
        b.close()
