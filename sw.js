const CACHE_NAME = 'sonobody-v3.1.0';
const CORE_ASSETS = [
  './',
  './index.html',
  './sonobody_phone_probe.html',
  './models/body_shell_manifest.json',
  './models/body_shell.glb',
  './models/head_face_v1_manifest.json',
  './models/head_face_v1.glb',
  './models/neck_bp_v1_manifest.json',
  './models/neck_bp_v1.glb',
  './models/thorax_abd_v1_manifest.json',
  './models/thorax_abd_v1.glb',
  './models/spine_pain_v1_manifest.json',
  './models/spine_pain_v1.glb',
  './models/hip_v2_manifest.json',
  './models/hip_v2.glb',
  './models/lower_limb_v1_manifest.json',
  './models/lower_limb_v1.glb',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE_ASSETS).catch(() => undefined))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// Network-first for HTML/JS/CSS/JSON app-shell so new releases load immediately offline-ready;
// cache-first for static 3D GLB binaries.
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  const p = url.pathname;
  const isGlb = p.endsWith('.glb');

  if (isGlb) {
    event.respondWith(
      caches.match(event.request).then((hit) => {
        if (hit) return hit;
        return fetch(event.request).then((resp) => {
          if (resp && resp.ok && resp.type === 'basic') {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
          }
          return resp;
        });
      })
    );
    return;
  }

  event.respondWith(
    fetch(event.request)
      .then((resp) => {
        if (resp && resp.ok && resp.type === 'basic') {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        }
        return resp;
      })
      .catch(() => caches.match(event.request))
  );
});
