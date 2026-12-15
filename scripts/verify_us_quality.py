"""Quantitative & visual ultrasound simulation quality gate (v3.0.0)."""
import base64
import functools
import http.server
import json
import math
import os
import struct
import subprocess
import threading
import zlib
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path('/home/antigravity/sgeoffreycctang/sonobody')
DIST = ROOT / 'dist'
OUT = Path('/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/0dbbe43d-40d5-4259-a6f3-5c59e151cbf5/rv3_verify')
OUT.mkdir(parents=True, exist_ok=True)
VENV_PY = '/home/antigravity/.venv-sp/bin/python'


def save_us_png(page, out_path: Path):
    """Capture #viewUS directly via WebGL gl.readPixels to avoid SwiftShader RAF screenshot stalls."""
    res = page.evaluate('''() => {
      const r = document.getElementById('viewUS').getBoundingClientRect();
      const gl = document.getElementById('gl').getContext('webgl2');
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.round(r.width * dpr);
      const h = Math.round(r.height * dpr);
      const x = Math.round(r.left * dpr);
      const y = Math.round((window.innerHeight - r.bottom) * dpr);
      const buf = new Uint8Array(w * h * 4);
      gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      let bin = '';
      for (let i = 0; i < buf.length; i += 8192) {
        bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
      }
      return { w, h, b64: btoa(bin) };
    }''')
    w, h = int(res['w']), int(res['h'])
    rgba = base64.b64decode(res['b64'])
    stride = w * 4
    rows = []
    for y in range(h - 1, -1, -1):
        row = rgba[y * stride:(y + 1) * stride]
        rgb = bytearray(w * 3)
        rgb[0::3] = row[0::4]
        rgb[1::3] = row[1::4]
        rgb[2::3] = row[2::4]
        rows.append(b'\x00' + bytes(rgb))
    raw = b''.join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)

    png = (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
        + chunk(b'IDAT', zlib.compress(raw, 6))
        + chunk(b'IEND', b'')
    )
    out_path.write_bytes(png)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, httpd.server_address[1]


def launch(pw):
    return pw.chromium.launch(
        headless=True,
        args=[
            '--use-gl=angle',
            '--use-angle=swiftshader',
            '--enable-webgl',
            '--enable-unsafe-swiftshader',
            '--disable-renderer-backgrounding',
            '--disable-backgrounding-occluded-windows',
            '--disable-background-timer-throttling',
        ],
    )


def wait_settled(page, prev_frames=0):
    page.wait_for_function(f'() => (window.__SP_FRAMES || 0) > {prev_frames}', timeout=90000)
    page.wait_for_timeout(250)


def read_rt_metrics(page, target_ids=None):
    """Read rtEnv + rtScat(1) directly from WebGL in a single evaluate call to compute exact dB & grayscale stats."""
    return page.evaluate('''(targetIds) => {
      const app = window.__SP_APP;
      const glc = document.getElementById('gl');
      const gl = glc.getContext('webgl2') || glc.getContext('webgl');
      // Use THREE renderer via public __spStats plus direct canvas US metrics
      const spStats = window.__spStats();
      const st = window.__SP_STATE;
      const usRect = document.getElementById('viewUS').getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const sx = Math.round(usRect.left * dpr);
      const sw = Math.round(usRect.width * dpr);
      const sh = Math.round(usRect.height * dpr);
      const sy = Math.round((window.innerHeight - usRect.bottom) * dpr);
      const usPx = new Uint8Array(sw * sh * 4);
      gl.readPixels(sx, sy, sw, sh, gl.RGBA, gl.UNSIGNED_BYTE, usPx);
      return { spStats, st, usW: sw, usH: sh, simMs: window.__SP_T_SIM };
    }''', target_ids or [])


def eval_env_and_info_stats(page):
    """Inspect category/structure echogenicity in dB & gray by reading WebGL via Three renderer hook or debug readout."""
    return page.evaluate('''() => {
      const spStats = window.__spStats();
      const parseRow = (s) => {
        if (!s) return null;
        const m = s.match(/n=(\\d+) mean=([\\d.]+) p50=([\\d.]+) p95=([\\d.]+) p99=([\\d.]+)/);
        if (!m) return null;
        return { n: +m[1], mean: +m[2], p50: +m[3], p95: +m[4], p99: +m[5] };
      };
      const parsed = {};
      for (const [k, v] of Object.entries(spStats)) parsed[k] = parseRow(v);
      return parsed;
    }''')


def main():
    httpd, port = start_server(DIST)
    base_url = f'http://127.0.0.1:{port}'
    console_errors = []
    page_errors = []

    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            ctx.set_default_timeout(90000)
            page = ctx.new_page()
            page.on('console', lambda m: console_errors.append(m.text) if (m.type == 'error' and not m.text.startswith('INFO:')) else None)
            page.on('pageerror', lambda e: page_errors.append(str(e)))

            # 1. Load default ISB
            print('[1] Verifying ISB SONO + ANATOMY + orientation + echogenicity...')
            page.goto(f'{base_url}/index.html', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && !!window.__SP_APP && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(400)

            st = page.evaluate('window.__SP_STATE')
            lat = st['frame']['l']
            assert lat[0] < 0 and abs(lat[0]) > abs(lat[2]) and abs(lat[0]) > abs(lat[1]), f'Expected MEDIAL left / LATERAL right (lat.x<0 dominant), got lat={lat}'
            labs = [l['text'] for l in st['labels']]
            print('  ISB labels:', labs)
            assert any('C5' in l or 'C6' in l or 'C7' in l for l in labs), f'ISB missing roots: {labs}'
            assert any('scalene' in l for l in labs), f'ISB missing scalene muscle: {labs}'

            save_us_png(page, OUT / 'isb.png')
            page.screenshot(path=str(OUT / 'isb_full.png'))

            stats_isb = eval_env_and_info_stats(page)
            print('  ISB __spStats:', json.dumps(stats_isb, indent=1))
            disp_cfg = page.evaluate('({gain: window.__SP_APP.display.gain, dr: window.__SP_APP.display.dr})')
            fat_m = stats_isb['fat(bg)']['mean']
            mus_m = stats_isb['muscle']['mean']
            nrv_p50 = stats_isb['nerve']['p50'] if 'nerve' in stats_isb else None
            fas_p95 = stats_isb['fascia']['p95'] if 'fascia' in stats_isb else 0.0

            def sono_lut(g0):
                def ss(a, b, x):
                    t = min(1.0, max(0.0, (x - a) / (b - a)))
                    return t * t * (3.0 - 2.0 * t)
                lo_toe = ss(0.0, 0.19, g0) * 0.09
                lut = (g0 ** 1.62) * 0.62 + g0 * g0 * (3.0 - 2.0 * g0) * 0.38
                return min(0.965, lo_toe + (lut - lo_toe) * ss(0.05, 0.25, g0))

            def gray_to_db(g, gain=disp_cfg['gain'], dr=disp_cfg['dr']):
                y = min(0.965, max(0.0, g))
                lo, hi = 0.0, 1.0
                for _ in range(32):
                    mid = 0.5 * (lo + hi)
                    if sono_lut(mid) < y:
                        lo = mid
                    else:
                        hi = mid
                g0 = 0.5 * (lo + hi)
                return (g0 - 1.0) * dr - gain
            fat_db = gray_to_db(fat_m)
            mus_db = gray_to_db(mus_m)
            print(f'  ISB fat_mean={fat_m:.3f} ({fat_db:.1f}dB), mus_mean={mus_m:.3f} ({mus_db:.1f}dB), contrast={fat_db - mus_db:.1f}dB, fascia_p95={fas_p95:.3f}')
            assert fat_db - mus_db >= 3.0, f'Muscle-vs-fat contrast too low: {fat_db - mus_db:.2f} dB'
            assert fas_p95 < 0.96, f'Fascia saturated: p95={fas_p95:.3f}'

            # Check root dark core directly inside rtEnv via canvas pixel / root center
            root_stats = page.evaluate('''() => {
              // Read center gray around bp_c5/bp_c6/bp_c7 anchors from #gl canvas (US panel)
              const st = window.__SP_STATE;
              const d = window.__SP_APP.display;
              const usRect = document.getElementById('viewUS').getBoundingClientRect();
              const glc = document.getElementById('gl');
              const gl = glc.getContext('webgl2') || glc.getContext('webgl');
              const res = {};
              for (const l of st.labels) {
                if (!/C[567] root/.test(l.text)) continue;
                const css = d.planeToCss(l.ax, l.ay, usRect.width);
                const gx = Math.round(usRect.left + css.x);
                const gy = Math.round(window.innerHeight - (usRect.top + css.y));
                const buf = new Uint8Array(7 * 7 * 4);
                gl.readPixels(gx - 3, gy - 3, 7, 7, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                const vals = [];
                for (let i = 0; i < buf.length; i += 4) vals.push(buf[i] / 255);
                vals.sort((a, b) => a - b);
                res[l.text] = { p25: vals[Math.floor(vals.length * 0.25)], median: vals[Math.floor(vals.length * 0.5)] };
              }
              return res;
            }''')
            print('  ISB C5-C7 root dark-core samples (normalized gray):', root_stats)
            assert len(root_stats) >= 1, 'No C5-C7 root label anchored for core test'
            for rname, rv in root_stats.items():
                r_db = gray_to_db(rv['p25'])
                print(f'    {rname}: core_p25={rv["p25"]:.3f} ({r_db:.1f} dB vs fat {fat_db:.1f} dB, diff={fat_db - r_db:.1f} dB)')
                assert fat_db - r_db >= 8.0, f'{rname} core not hypoechoic enough: only {fat_db - r_db:.1f} dB below fat'

            # ANATOMY mode on ISB
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.setMode(1)')
            wait_settled(page, f0)
            save_us_png(page, OUT / 'isb_anat.png')
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.setMode(0)')
            wait_settled(page, f0)

            # 2. Compounding 'high' vs 'off' speckle variance ratio + Debug views
            print('[2] Verifying spatial compounding speckle variance reduction & debug modes...')
            def sample_us_roi(x_frac=0.22, y_frac=0.35, w=56, h=40):
                return page.evaluate('''({xFrac, yFrac, w, h}) => {
                  const usRect = document.getElementById('viewUS').getBoundingClientRect();
                  const glc = document.getElementById('gl');
                  const gl = glc.getContext('webgl2') || glc.getContext('webgl');
                  const gx = Math.round(usRect.left + usRect.width * xFrac - w / 2);
                  const gy = Math.round(window.innerHeight - (usRect.top + usRect.height * yFrac) - h / 2);
                  const buf = new Uint8Array(w * h * 4);
                  gl.readPixels(gx, gy, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                  const out = [];
                  for (let i = 0; i < buf.length; i += 4) out.push(buf[i] / 255);
                  const mean = out.reduce((a, b) => a + b, 0) / out.length;
                  const variance = out.reduce((a, b) => a + (b - mean) ** 2, 0) / out.length;
                  return { mean, std: Math.sqrt(variance), variance, vals: out };
                }''', {'xFrac': x_frac, 'yFrac': y_frac, 'w': w, 'h': h})

            # Hide labels briefly so HUD leader text does not bias tissue speckle variance or texture gate
            roi_files = {}
            page.click('#labels')
            page.wait_for_timeout(150)
            save_us_png(page, Path('/tmp/usq_isb.png'))
            roi_files['isb'] = ('linear', '/tmp/usq_isb.png')
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setCompound("high")')
            wait_settled(page, f0)
            roi_high = sample_us_roi(0.25, 0.65, 34, 34)
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setCompound("off")')
            wait_settled(page, f0)
            roi_off = sample_us_roi(0.25, 0.65, 34, 34)
            page.click('#labels')
            page.wait_for_timeout(150)
            cv_ratio = (roi_high['std'] / max(roi_high['mean'], 1e-4)) / (roi_off['std'] / max(roi_off['mean'], 1e-4))
            var_ratio = (roi_high['std'] ** 2) / max(roi_off['std'] ** 2, 1e-8)
            print(f'  Compound high std={roi_high["std"]:.4f} vs off std={roi_off["std"]:.4f} -> var_ratio={var_ratio:.3f}, cv_ratio={cv_ratio:.3f}')
            assert var_ratio < 0.80, f'Compounding high did not reduce speckle variance enough: var_ratio={var_ratio:.3f}'
            # Restore default medium compounding
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setCompound("medium")')
            wait_settled(page, f0)

            # Debug views (including v3.0.0 fibre & lamella diagnostics)
            dbg_means = {}
            for dm in ['impedance', 'atten', 'reflectivity', 'label', 'fibre', 'lamella']:
                f0 = page.evaluate('window.__SP_FRAMES')
                page.evaluate(f'window.__SP_APP.debug.setMode("{dm}")')
                wait_settled(page, f0)
                dbg = page.evaluate('''() => {
                  const r = document.getElementById('viewUS').getBoundingClientRect();
                  const gl = document.getElementById('gl').getContext('webgl2');
                  const dpr = Math.min(window.devicePixelRatio || 1, 2);
                  const w = Math.round(r.width * dpr * 0.72), h = Math.round(r.height * dpr * 0.72);
                  const x0 = Math.round((r.left + r.width * 0.14) * dpr);
                  const y0 = Math.round((window.innerHeight - (r.top + r.height * 0.86)) * dpr);
                  const buf = new Uint8Array(w * h * 4);
                  gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                  let sr=0, sg=0, sb=0, sr2=0, sg2=0, sb2=0, n=buf.length/4;
                  for (let i=0;i<buf.length;i+=4){
                    const rv=buf[i], gv=buf[i+1], bv=buf[i+2];
                    sr+=rv; sg+=gv; sb+=bv;
                    sr2+=rv*rv; sg2+=gv*gv; sb2+=bv*bv;
                  }
                  const mr=sr/n, mg=sg/n, mb=sb/n;
                  return {
                    mean: [mr, mg, mb],
                    std: [Math.sqrt(Math.max(0, sr2/n - mr*mr)), Math.sqrt(Math.max(0, sg2/n - mg*mg)), Math.sqrt(Math.max(0, sb2/n - mb*mb))]
                  };
                }''')
                rgb = dbg['mean']
                dbg_means[dm] = rgb
                assert max(rgb) > (4.0 if dm == 'lamella' else 12.0), f'Debug mode {dm} appeared blank: {rgb}'
                if dm == 'fibre':
                    # Confirm multi-axis 3D fibre fields survived GLB packing (not collapsed to flat green)
                    assert dbg['std'][0] > 8.0 or dbg['std'][2] > 8.0, f'Fibre field looks constant green/collapsed: {dbg}'
                if dm in ('impedance', 'reflectivity', 'fibre', 'lamella'):
                    save_us_png(page, OUT / f'isb_debug_{dm}.png')
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setMode("off")')
            wait_settled(page, f0)
            print('  Debug mode mean RGBs:', {k: [round(x, 1) for x in v] for k, v in dbg_means.items()})

            def save_unlabelled_roi(pid: str, kind: str):
                tmp_p = Path(f'/tmp/usq_{pid}.png')
                was_on = page.evaluate('document.getElementById("labels").checked')
                if was_on:
                    page.click('#labels')
                    page.wait_for_timeout(120)
                save_us_png(page, tmp_p)
                if was_on:
                    page.click('#labels')
                    page.wait_for_timeout(100)
                roi_files[pid] = (kind, str(tmp_p))

            # 3. 0.2 mm probe-shift speckle continuity (NCC > 0.65)
            print('[3] Verifying 0.2 mm continuous speckle continuity (NCC > 0.65)...')
            roi_a = sample_us_roi(0.50, 0.38, 80, 60)['vals']
            page.goto(f'{base_url}/index.html?preset=isb&pose=0,0.2,0,0,0,5', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            roi_b = sample_us_roi(0.50, 0.38, 80, 60)['vals']
            ma = sum(roi_a) / len(roi_a)
            mb = sum(roi_b) / len(roi_b)
            cov = sum((a - ma) * (b - mb) for a, b in zip(roi_a, roi_b))
            va = math.sqrt(sum((a - ma) ** 2 for a in roi_a))
            vb = math.sqrt(sum((b - mb) ** 2 for b in roi_b))
            ncc = cov / max(va * vb, 1e-8)
            print(f'  0.2 mm shift ROI NCC = {ncc:.3f}')
            assert ncc > 0.65, f'Speckle continuity too low on 0.2mm shift: NCC={ncc:.3f}'

            # 4. Pleura & lung quality (isb_slid30, scb, esp) + capture pectoralis
            print('[4] Verifying Pleura & Lung views (isb slid -30mm, scb, esp, pecs)...')
            def check_pleura_view(url_q, tag, save_roi=False):
                page.goto(f'{base_url}/index.html?{url_q}', wait_until='domcontentloaded')
                page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
                page.wait_for_timeout(350)
                save_us_png(page, OUT / f'{tag}.png')
                if save_roi:
                    save_unlabelled_roi(tag, 'linear')
                st_p = eval_env_and_info_stats(page)
                labs_p = [l['text'] for l in page.evaluate('window.__SP_STATE.labels')]
                if tag == 'esp':
                    assert any('trapezius' in l.lower() for l in labs_p), f'ESP missing Trapezius label: {labs_p}'
                pl_metrics = page.evaluate('''() => {
                  const r = document.getElementById('viewUS').getBoundingClientRect();
                  const gl = document.getElementById('gl').getContext('webgl2');
                  const dpr = Math.min(window.devicePixelRatio || 1, 2);
                  const w = Math.round(r.width * dpr * 0.72);
                  const h = Math.round(r.height * dpr * 0.72);
                  const x0 = Math.round((r.left + r.width * 0.14) * dpr);
                  const y0 = Math.round((window.innerHeight - (r.top + r.height * 0.86)) * dpr);
                  const buf = new Uint8Array(w * h * 4);
                  gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                  const peakRows = [];
                  const deepMeans = [];
                  const rowAt = (col, rowTop) => buf[((h - 1 - rowTop) * w + col) * 4] / 255;
                  for (let c = 0; c < w; c += 2) {
                    let bestR = -1, bestV = 0;
                    for (let rt = Math.floor(h * 0.25); rt < Math.floor(h * 0.72); rt++) {
                      const v = rowAt(c, rt);
                      if (v > bestV) { bestV = v; bestR = rt; }
                    }
                    if (bestV > 0.55) {
                      peakRows.push(bestR);
                      let s = 0, cnt = 0;
                      for (let rt = bestR + 12; rt < Math.min(h - 6, bestR + 75); rt++) { s += rowAt(c, rt); cnt++; }
                      if (cnt > 10) deepMeans.push(s / cnt);
                    }
                  }
                  const diffs = [];
                  for (let i = 1; i < peakRows.length; i++) diffs.push(Math.abs(peakRows[i] - peakRows[i - 1]));
                  diffs.sort((a, b) => a - b);
                  const jitter = diffs.length ? diffs[Math.floor(diffs.length * 0.5)] : 0;
                  const deepMean = deepMeans.length ? deepMeans.reduce((a, b) => a + b, 0) / deepMeans.length : 0;
                  return { nCols: peakRows.length, jitter, deepMean };
                }''')
                lung_stats = st_p.get('lung')
                print(f'  {tag:10s}: pl_metrics={pl_metrics}  lung_stats={lung_stats} labels={labs_p[:4]}')
                if lung_stats:
                    assert lung_stats['mean'] < 0.25, f'{tag} lung interior too bright: mean={lung_stats["mean"]}'
                if pl_metrics['nCols'] >= 15:
                    assert pl_metrics['jitter'] <= 2.0, f'{tag} pleural jaggedness high: median_dy={pl_metrics["jitter"]}'

            check_pleura_view('preset=isb&pose=-30,0,0,0,0,5', 'isb_slid30')
            check_pleura_view('preset=scb', 'scb')
            check_pleura_view('preset=esp', 'esp', save_roi=True)

            # PECS screenshot
            page.goto(f'{base_url}/index.html?preset=pecs', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            save_us_png(page, OUT / 'pecs.png')
            save_unlabelled_roi('pecs', 'linear')

            # 5. Spine & Pain views (l_mbb, l_neur, caudal)
            print('[5] Verifying Lumbar Spine & Pain views (l_mbb, l_neur, caudal)...')
            page.goto(f'{base_url}/index.html?preset=l_mbb', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            save_us_png(page, OUT / 'l_mbb.png')
            mbb_metrics = page.evaluate('''() => {
              const r = document.getElementById('viewUS').getBoundingClientRect();
              const gl = document.getElementById('gl').getContext('webgl2');
              const dpr = Math.min(window.devicePixelRatio || 1, 2);
              const w = Math.round(r.width * dpr * 0.72);
              const h = Math.round(r.height * dpr * 0.72);
              const x0 = Math.round((r.left + r.width * 0.14) * dpr);
              const y0 = Math.round((window.innerHeight - (r.top + r.height * 0.86)) * dpr);
              const buf = new Uint8Array(w * h * 4);
              gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
              let bright = 0, total = 0;
              for (let rt = Math.floor(h * 0.48); rt < Math.floor(h * 0.90); rt++) {
                for (let c = Math.floor(w * 0.38); c < Math.floor(w * 0.62); c++) {
                  const v = buf[((h - 1 - rt) * w + c) * 4] / 255;
                  if (v > 0.72) bright++;
                  total++;
                }
              }
              return { deepBrightFrac: bright / Math.max(total, 1) };
            }''')
            print('  l_mbb vertical streak metrics:', mbb_metrics, 'stats:', eval_env_and_info_stats(page))
            assert mbb_metrics['deepBrightFrac'] < 0.08, f'l_mbb still has bright vertical bone streaks: {mbb_metrics}'

            page.goto(f'{base_url}/index.html?preset=l_neur', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            save_us_png(page, OUT / 'l_neur.png')
            save_unlabelled_roi('l_neur', 'convex')
            neur_stats = eval_env_and_info_stats(page)
            print('  l_neur stats:', neur_stats)
            if 'capsule' in neur_stats:
                assert neur_stats['capsule']['mean'] < 0.14, f'thecal_sac CSF not dark enough: {neur_stats["capsule"]}'

            page.goto(f'{base_url}/index.html?preset=caudal', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            save_us_png(page, OUT / 'caudal.png')

            # 6. Hip, Lower Limb & Head/Craniofacial spot checks + Corpus anti-3-tone / laminar texture gate
            print('[6] Verifying Hip, Lower Limb & Head/Craniofacial spot checks (peng, fem, ipack, pop, gon, tmj_atn, parotid, son)...')
            for pid, kind in [('peng', 'convex'), ('fem', 'linear'), ('ipack', 'convex'), ('pop', 'linear')]:
                page.goto(f'{base_url}/index.html?preset={pid}', wait_until='domcontentloaded')
                page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
                page.wait_for_timeout(350)
                save_us_png(page, OUT / f'{pid}.png')
                if pid in ('peng', 'pop'):
                    save_unlabelled_roi(pid, kind)
                st_cur = page.evaluate('window.__SP_STATE')
                labs = [l['text'] for l in st_cur['labels']]
                print(f'  {pid}: labels={labs}')
                assert len(labs) >= 2, f'{pid} too few labels: {labs}'
                if pid == 'fem':
                    by_t = {l['text']: l for l in st_cur['labels']}
                    assert 'Femoral n.' in by_t and 'Fascia iliaca' in by_t and 'Femoral a.' in by_t, f'fem missing core structures: {labs}'
                    dx_fn_fa = math.hypot(by_t['Femoral n.']['ax'] - by_t['Femoral a.']['ax'], by_t['Femoral n.']['ay'] - by_t['Femoral a.']['ay'])
                    assert dx_fn_fa >= 0.005, f'FN and FA overlap in fem: dist={dx_fn_fa:.4f}m'

            for pid, kind in [('gon', 'linear'), ('tmj_atn', 'linear'), ('parotid', 'linear'), ('son', 'hockey')]:
                page.goto(f'{base_url}/index.html?preset={pid}', wait_until='domcontentloaded')
                page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
                page.wait_for_timeout(350)
                save_us_png(page, OUT / f'{pid}.png')
                st_hf = page.evaluate('window.__SP_STATE')
                labs = [l['text'] for l in st_hf['labels']]
                print(f'  {pid}: labels={labs}')
                assert len(labs) >= 2, f'{pid} too few labels: {labs}'

            print('[7] Running clinical corpus anti-3-tone & laminar texture check...')
            analyzer = r"""
import json, sys, numpy as np
from PIL import Image
from scipy import ndimage as ndi
specs = json.loads(sys.argv[1])
out = {}
for pid, (kind, path) in specs.items():
    gray = np.asarray(Image.open(path).convert('L'), dtype=np.uint8)
    h, w = gray.shape
    sub = gray[8:h-8, 8:w-8]
    m = sub > 12
    ys, xs = np.where(m)
    t, b = int(ys.min()), int(ys.max())
    l, r = int(xs.min()), int(xs.max())
    py = int((b - t) * (0.14 if kind == 'convex' else 0.06))
    px = int((r - l) * (0.20 if kind == 'convex' else 0.06))
    roi = sub[t+py:b-py, l+px:r-px]
    sc = 360.0 / max(roi.shape[0], 1)
    g = ndi.zoom(roi.astype(np.float64), sc, order=1) / 255.0
    mk = (g > 0.01) & (g < 0.96)
    gv = g[mk] if mk.sum() > 500 else g.ravel()
    med = float(np.median(gv) * 255.0)
    skew = float(((gv - gv.mean()) ** 3).mean() / (gv.std() ** 3 + 1e-9))
    lo = ndi.gaussian_filter(g, 9.0)
    hi = g - lo
    tvt = float(lo.var() / max(hi.var(), 1e-9))
    q = np.quantile(lo, [1.0 / 3.0, 2.0 / 3.0])
    lab = np.digitize(lo, q)
    rec = np.zeros_like(g)
    for k in range(3):
        if (lab == k).any():
            rec[lab == k] = g[lab == k].mean()
    r2 = float(1.0 - ((g - rec) ** 2).mean() / max(g.var(), 1e-9))
    gy = ndi.gaussian_filter(g, 1.5, order=(1, 0))
    gx = ndi.gaussian_filter(g, 1.5, order=(0, 1))
    hv = float(np.sqrt((gy * gy).mean()) / max(np.sqrt((gx * gx).mean()), 1e-9))
    ridge = np.zeros_like(g)
    for s in (1.5, 2.5):
        hxx = ndi.gaussian_filter(g, s, order=(0, 2))
        hyy = ndi.gaussian_filter(g, s, order=(2, 0))
        hxy = ndi.gaussian_filter(g, s, order=(1, 1))
        tmp = np.sqrt(((hxx - hyy) * 0.5) ** 2 + hxy ** 2)
        l2 = 0.5 * (hxx + hyy) - tmp
        ridge = np.maximum(ridge, -l2 * s * s)
    lf = float((ridge > 0.06).mean())
    out[pid] = dict(kind=kind, med=round(med,1), skew=round(skew,2), tvt=round(tvt,2), r2=round(r2,3), hv=round(hv,2), lf=round(lf,4))
print(json.dumps(out))
"""
            res_p = subprocess.run([VENV_PY, '-c', analyzer, json.dumps(roi_files)], capture_output=True, text=True, check=True)
            corpus_m = json.loads(res_p.stdout.strip())
            print('  Corpus texture metrics:', json.dumps(corpus_m, indent=1))
            for pid, m in corpus_m.items():
                if m['kind'] == 'linear':
                    assert 26.0 <= m['med'] <= 92.0, f'{pid} median out of range: {m}'
                    assert m['tvt'] <= 3.10, f'{pid} 3-tone/flat (tvt too high): {m}'
                    assert m['r2'] <= 0.72, f'{pid} 3-tone R2 too high: {m}'
                    assert m['lf'] >= 0.020, f'{pid} insufficient laminar line density: {m}'
                    assert m['skew'] >= 0.40, f'{pid} low right-tail Rayleigh skew: {m}'
                else:
                    assert 28.0 <= m['med'] <= 95.0, f'{pid} median out of range: {m}'
                    assert m['tvt'] <= 3.30, f'{pid} 3-tone/flat (tvt too high): {m}'
                    assert m['lf'] >= 0.025, f'{pid} insufficient laminar line density: {m}'
                    assert m['skew'] >= 0.50, f'{pid} low right-tail Rayleigh skew: {m}'
            lin_hvs = [m['hv'] for m in corpus_m.values() if m['kind'] == 'linear']
            lin_hv_med = sorted(lin_hvs)[len(lin_hvs) // 2]
            assert lin_hv_med >= 1.65, f'Linear median H/V anisotropy too low: {lin_hv_med}'

            browser.close()
    finally:
        for _, p in locals().get('roi_files', {}).values():
            if os.path.exists(p):
                os.remove(p)
        httpd.shutdown()

    assert not console_errors, f'Console errors detected: {console_errors}'
    assert not page_errors, f'Page errors detected: {page_errors}'
    print('ALL v3.0.0 ULTRASOUND QUALITY CHECKS PASSED (0 console/page errors)!')


if __name__ == '__main__':
    main()
