"""Quantitative & visual ultrasound simulation quality gate (P2-14)."""
import functools
import http.server
import json
import math
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path('/home/antigravity/sgeoffreycctang/sonobody')
DIST = ROOT / 'dist'
OUT = Path('/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/0dbbe43d-40d5-4259-a6f3-5c59e151cbf5/rv2_after')
OUT.mkdir(parents=True, exist_ok=True)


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

            page.locator('#viewUS').screenshot(path=str(OUT / 'isb.png'))
            page.screenshot(path=str(OUT / 'isb_full.png'))

            stats_isb = eval_env_and_info_stats(page)
            print('  ISB __spStats:', json.dumps(stats_isb, indent=1))
            fat_m = stats_isb['fat(bg)']['mean']
            mus_m = stats_isb['muscle']['mean']
            nrv_p50 = stats_isb['nerve']['p50'] if 'nerve' in stats_isb else None
            fas_p95 = stats_isb['fascia']['p95'] if 'fascia' in stats_isb else 0.0
            # Approximate dB gap from gamma^1.42 curve: db = (g^(1/1.42) - 1) * 60 - gain
            def gray_to_db(g, gain=-4.0, dr=60.0):
                return (max(g, 1e-4) ** (1.0 / 1.42) - 1.0) * dr - gain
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
            page.locator('#viewUS').screenshot(path=str(OUT / 'isb_anat.png'))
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

            # Hide labels briefly so HUD leader text does not bias tissue speckle variance
            page.click('#labels')
            page.wait_for_timeout(150)
            roi_high = sample_us_roi(0.22, 0.54, 34, 34)
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setCompound("off")')
            wait_settled(page, f0)
            roi_off = sample_us_roi(0.22, 0.54, 34, 34)
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setCompound("high")')
            wait_settled(page, f0)
            page.click('#labels')
            page.wait_for_timeout(150)
            cv_ratio = (roi_high['std'] / max(roi_high['mean'], 1e-4)) / (roi_off['std'] / max(roi_off['mean'], 1e-4))
            var_ratio = (roi_high['std'] ** 2) / max(roi_off['std'] ** 2, 1e-8)
            print(f'  Compound high std={roi_high["std"]:.4f} vs off std={roi_off["std"]:.4f} -> var_ratio={var_ratio:.3f}, cv_ratio={cv_ratio:.3f}')
            assert var_ratio < 0.80, f'Compounding high did not reduce speckle variance enough: var_ratio={var_ratio:.3f}'

            # Debug views
            dbg_means = {}
            for dm in ['impedance', 'atten', 'reflectivity', 'label']:
                f0 = page.evaluate('window.__SP_FRAMES')
                page.evaluate(f'window.__SP_APP.debug.setMode("{dm}")')
                wait_settled(page, f0)
                rgb = page.evaluate('''() => {
                  const r = document.getElementById('viewUS').getBoundingClientRect();
                  const gl = document.getElementById('gl').getContext('webgl2');
                  const buf = new Uint8Array(64 * 64 * 4);
                  gl.readPixels(Math.round(r.left + r.width*0.5 - 32), Math.round(window.innerHeight - (r.top + r.height*0.5) - 32), 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                  let sr=0, sg=0, sb=0, n=buf.length/4;
                  for (let i=0;i<buf.length;i+=4){ sr+=buf[i]; sg+=buf[i+1]; sb+=buf[i+2]; }
                  return [sr/n, sg/n, sb/n];
                }''')
                dbg_means[dm] = rgb
                assert max(rgb) > 12, f'Debug mode {dm} appeared blank: {rgb}'
                if dm in ('impedance', 'reflectivity'):
                    page.locator('#viewUS').screenshot(path=str(OUT / f'isb_debug_{dm}.png'))
            f0 = page.evaluate('window.__SP_FRAMES')
            page.evaluate('window.__SP_APP.debug.setMode("off")')
            wait_settled(page, f0)
            print('  Debug mode mean RGBs:', {k: [round(x, 1) for x in v] for k, v in dbg_means.items()})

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

            # 4. Pleura & lung quality (isb_slid30, scb, esp) + capture pectoralis/whole spot-checks
            print('[4] Verifying Pleura & Lung views (isb slid -30mm, scb, esp)...')
            def check_pleura_view(url_q, tag):
                page.goto(f'{base_url}/index.html?{url_q}', wait_until='domcontentloaded')
                page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
                page.wait_for_timeout(350)
                page.locator('#viewUS').screenshot(path=str(OUT / f'{tag}.png'))
                st_p = eval_env_and_info_stats(page)
                # Inspect columns containing bright pleura in #viewUS canvas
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
                  // Note WebGL row 0 = bottom (deep); top = h-1 (shallow)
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
                print(f'  {tag:10s}: pl_metrics={pl_metrics}  lung_stats={lung_stats}')
                if lung_stats:
                    assert lung_stats['mean'] < 0.25, f'{tag} lung interior too bright: mean={lung_stats["mean"]}'
                if pl_metrics['nCols'] >= 15:
                    assert pl_metrics['jitter'] <= 2.0, f'{tag} pleural jaggedness high: median_dy={pl_metrics["jitter"]}'

            check_pleura_view('preset=isb&pose=-30,0,0,0,0,5', 'isb_slid30')
            check_pleura_view('preset=scb', 'scb')
            check_pleura_view('preset=esp', 'esp')

            # PECS screenshot
            page.goto(f'{base_url}/index.html?preset=pecs', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            page.locator('#viewUS').screenshot(path=str(OUT / 'pecs.png'))

            # 5. Spine & Pain views (l_mbb, l_neur, caudal)
            print('[5] Verifying Lumbar Spine & Pain views (l_mbb, l_neur, caudal)...')
            page.goto(f'{base_url}/index.html?preset=l_mbb', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            page.locator('#viewUS').screenshot(path=str(OUT / 'l_mbb.png'))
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
              // Measure very bright vertical streaks near center column band deep below cortex (rows 45%..90% from top)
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
            page.locator('#viewUS').screenshot(path=str(OUT / 'l_neur.png'))
            neur_stats = eval_env_and_info_stats(page)
            print('  l_neur stats:', neur_stats)
            if 'capsule' in neur_stats:
                assert neur_stats['capsule']['mean'] < 0.14, f'thecal_sac CSF not dark enough: {neur_stats["capsule"]}'

            page.goto(f'{base_url}/index.html?preset=caudal', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
            page.wait_for_timeout(350)
            page.locator('#viewUS').screenshot(path=str(OUT / 'caudal.png'))

            # 6. Hip & Lower Limb spot checks (peng, ipack)
            print('[6] Verifying Hip & Lower Limb spot checks (peng, ipack)...')
            for pid in ['peng', 'ipack']:
                page.goto(f'{base_url}/index.html?preset={pid}', wait_until='domcontentloaded')
                page.wait_for_function('() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1', timeout=90000)
                page.wait_for_timeout(350)
                page.locator('#viewUS').screenshot(path=str(OUT / f'{pid}.png'))
                labs = [l['text'] for l in page.evaluate('window.__SP_STATE.labels')]
                print(f'  {pid}: labels={labs}')
                assert len(labs) >= 2, f'{pid} too few labels: {labs}'

            browser.close()
    finally:
        httpd.shutdown()

    assert not console_errors, f'Console errors detected: {console_errors}'
    assert not page_errors, f'Page errors detected: {page_errors}'
    print('ALL P2-14 ULTRASOUND QUALITY CHECKS PASSED (0 console/page errors)!')


if __name__ == '__main__':
    main()
