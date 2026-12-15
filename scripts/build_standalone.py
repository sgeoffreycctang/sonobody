"""Build a single self-contained Whole-Body offline HTML file (dist/sonobody.html).

python3 scripts/build_standalone.py [out.html]

Runs `vite build`, then inlines the JS bundle, CSS, and gzipped base64 GLB + JSON
manifests for the Whole-Body shell, Neck/BP/Shoulder pod, and Hip/Pelvis pod.
"""
import base64
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'dist' / 'sonobody.html'

subprocess.run(['npx', 'vite', 'build'], cwd=ROOT, check=True)
dist = ROOT / 'dist'
html = (dist / 'index.html').read_text()


def inline_js(m):
    src = m.group(1)
    js = (dist / src.lstrip('./')).read_text()
    js = re.sub(r'</(script)', r'<\\/\1', js, flags=re.IGNORECASE)
    return f'<script type="module">{js}</script>'


def inline_css(m):
    css = (dist / m.group(1).lstrip('./')).read_text()
    return f'<style>{css}</style>'


models = ROOT / 'public' / 'models'
pod_files = {
    'shell': ('body_shell_manifest.json', 'body_shell.glb'),
    'head_face': ('head_face_v1_manifest.json', 'head_face_v1.glb'),
    'neck_bp': ('neck_bp_v1_manifest.json', 'neck_bp_v1.glb'),
    'thorax_abd': ('thorax_abd_v1_manifest.json', 'thorax_abd_v1.glb'),
    'spine_pain': ('spine_pain_v1_manifest.json', 'spine_pain_v1.glb'),
    'hip': ('hip_v2_manifest.json', 'hip_v2.glb'),
    'lower_limb': ('lower_limb_v1_manifest.json', 'lower_limb_v1.glb'),
}

manifests = {}
glbs_gz_b64 = {}
gz_total = 0
for key, (man_f, glb_f) in pod_files.items():
    manifests[key] = json.loads((models / man_f).read_text())
    gz = gzip.compress((models / glb_f).read_bytes(), compresslevel=9)
    gz_total += len(gz)
    glbs_gz_b64[key] = base64.b64encode(gz).decode('ascii')

bundle = {'manifests': manifests, 'glbsGzB64': glbs_gz_b64}
safe_bundle = json.dumps(bundle, separators=(',', ':')).replace('</script', '<\\/script')
data = f'<script>window.__SB_BUNDLE={safe_bundle};</script>'
html = html.replace('</head>\n<body>', '</head>\n<body>\n' + data, 1)

html = re.sub(r'<script type="module" crossorigin src="([^"]+)"></script>', inline_js, html)
html = re.sub(r'<link rel="stylesheet" crossorigin href="([^"]+)">', inline_css, html)
assert 'src="./assets' not in html and 'href="./assets' not in html, 'asset not inlined'

dist_out = dist / 'sonobody.html'
dist_out.write_text(html)
if out.resolve() != dist_out.resolve():
    out.write_text(html)
print(f'wrote {out} {out.stat().st_size / 1e6:.2f} MB (whole-body glb_gz {gz_total / 1e6:.2f} MB)')
