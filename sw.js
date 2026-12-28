/* SonoBody v6.3.0 Scoped & Verified Service Worker */
const CACHE_PREFIX = 'sonobody-cache-v5-';
const LKG_NAME = 'sonobody-cache-v5-lkg';
const OPTIONAL_CACHE_NAME = 'sonobody-cache-v5-optional';
const FALLBACK_VERSION = '6.3.0';

const FALLBACK_CORE_URLS = [
  './',
  './index.html',
  './sonobody_phone_probe.html',
  './asset_manifest.json',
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
  './models/upper_limb_v1_manifest.json',
  './models/upper_limb_v1.glb',
  './models/neurovascular_curves_v5.json',
];

let cachedSpecPromise = null;

function normalizeRelUrl(u) {
  if (!u || u === '.' || u === './') return './';
  return u.startsWith('./') ? u : `./${u.replace(/^\/+/, '')}`;
}

function extractDistAssetsFromHtml(html) {
  const found = [];
  const re = /(?:src|href)=["'](\.?\/?assets\/[^"']+)["']/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    found.push(normalizeRelUrl(m[1]));
  }
  return [...new Set(found)];
}

async function readServedIndexHtml(reload) {
  try {
    const resp = await fetch(new Request('./index.html', { cache: reload ? 'reload' : 'no-store' }));
    if (resp && resp.ok) {
      return await resp.text();
    }
  } catch {
    // Fall back to cached index.html if offline
  }
  const cached = await caches.match('./index.html');
  if (cached) {
    try {
      return await cached.text();
    } catch {}
  }
  return '';
}

async function loadManifestSpec({ reloadIndex = false, forceReloadManifest = false } = {}) {
  if (cachedSpecPromise && !forceReloadManifest && !reloadIndex) {
    return cachedSpecPromise;
  }
  const run = (async () => {
    let manifest = null;
    try {
      const resp = await fetch(new Request('./asset_manifest.json', { cache: forceReloadManifest ? 'reload' : 'no-store' }));
      if (resp && resp.ok) {
        manifest = await resp.json();
      }
    } catch {
      const cachedMan = await caches.match('./asset_manifest.json');
      if (cachedMan) {
        try {
          manifest = await cachedMan.json();
        } catch {}
      }
    }

    const version = (manifest && typeof manifest.version === 'string' && manifest.version) || FALLBACK_VERSION;
    const revision = (manifest && typeof manifest.manifestRevision === 'string' && manifest.manifestRevision) || version;
    const cacheName = `${CACHE_PREFIX}${revision}`;

    const coreSet = new Set(['./', './index.html', './asset_manifest.json']);
    if (manifest && Array.isArray(manifest.files)) {
      for (const f of manifest.files) {
        if (!f || !f.url || !f.precache || f.optional) continue;
        // dist_asset entries are verified dynamically against the currently served index.html below
        // so vite dev mode never fails trying to fetch unbuilt dist/assets/* files.
        if (f.category === 'dist_asset') continue;
        coreSet.add(normalizeRelUrl(f.url));
      }
    } else {
      for (const u of FALLBACK_CORE_URLS) coreSet.add(u);
    }

    const indexHtml = await readServedIndexHtml(reloadIndex);
    if (indexHtml) {
      for (const assetUrl of extractDistAssetsFromHtml(indexHtml)) {
        coreSet.add(assetUrl);
      }
    } else if (manifest && Array.isArray(manifest.files) && manifest.distBuilt) {
      for (const f of manifest.files) {
        if (f && f.category === 'dist_asset' && f.url) {
          coreSet.add(normalizeRelUrl(f.url));
        }
      }
    }

    return {
      version,
      revision,
      cacheName,
      coreUrls: [...coreSet],
    };
  })();

  if (!reloadIndex && !forceReloadManifest) {
    cachedSpecPromise = run;
  }
  return run;
}

async function verifyCacheStorage(cacheName, coreUrls, version) {
  const cache = await caches.open(cacheName);
  const checks = await Promise.all(
    coreUrls.map(async (url) => {
      const match = await cache.match(url);
      return { url, hit: Boolean(match && match.ok) };
    })
  );
  const missing = checks.filter((c) => !c.hit).map((c) => c.url);
  const lkgExists = await caches.has(LKG_NAME);
  return {
    type: 'SONOBODY_OFFLINE_STATUS',
    verified: missing.length === 0,
    missing,
    version,
    cacheName,
    lkgAvailable: lkgExists,
  };
}

async function broadcastOfflineStatus(status, targetClient = null) {
  if (targetClient && typeof targetClient.postMessage === 'function') {
    targetClient.postMessage(status);
    return;
  }
  const clients = await self.clients.matchAll({ includeUncontrolled: true, type: 'window' });
  for (const client of clients) {
    client.postMessage(status);
  }
}

async function promoteLkgCache(sourceCacheName, coreUrls) {
  const src = await caches.open(sourceCacheName);
  const lkg = await caches.open(LKG_NAME);
  const keepSet = new Set();
  for (const url of coreUrls) {
    const resp = await src.match(url);
    if (!resp || resp.status !== 200) {
      throw new Error(`Cannot promote LKG; missing verified entry: ${url}`);
    }
    const req = new Request(url);
    keepSet.add(req.url);
    await lkg.put(req, resp.clone());
  }
  const existing = await lkg.keys();
  await Promise.all(
    existing.filter((r) => !keepSet.has(r.url)).map((r) => lkg.delete(r))
  );
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const spec = await loadManifestSpec({ reloadIndex: true, forceReloadManifest: true });
      cachedSpecPromise = Promise.resolve(spec);
      const cache = await caches.open(spec.cacheName);

      try {
        const requests = spec.coreUrls.map((u) => new Request(u, { cache: 'reload' }));
        await cache.addAll(requests);
      } catch (err) {
        const status = await verifyCacheStorage(spec.cacheName, spec.coreUrls, spec.version);
        await broadcastOfflineStatus(status);
        throw err;
      }

      const status = await verifyCacheStorage(spec.cacheName, spec.coreUrls, spec.version);
      await broadcastOfflineStatus(status);
      if (!status.verified) {
        throw new Error(`Offline verification failed; missing: ${status.missing.join(', ')}`);
      }
      await self.skipWaiting();
    })()
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const spec = await loadManifestSpec({ reloadIndex: false, forceReloadManifest: false });
      const status = await verifyCacheStorage(spec.cacheName, spec.coreUrls, spec.version);

      if (status.verified) {
        try {
          await promoteLkgCache(spec.cacheName, spec.coreUrls);
          status.lkgAvailable = true;
        } catch {
          // Keep any prior LKG intact if promotion fails
        }
        const keys = await caches.keys();
        await Promise.all(
          keys
            .filter((k) => k.startsWith('sonobody-cache-') && k !== spec.cacheName && k !== LKG_NAME && k !== OPTIONAL_CACHE_NAME)
            .map((k) => caches.delete(k))
        );
      }

      await self.clients.claim();
      await broadcastOfflineStatus(status);
    })()
  );
});

self.addEventListener('message', (event) => {
  const data = event.data;
  if (!data || typeof data !== 'object') return;
  if (data.type === 'SONOBODY_CHECK_OFFLINE' || data.type === 'CHECK_OFFLINE_STATUS') {
    event.waitUntil(
      (async () => {
        let spec = await loadManifestSpec({ reloadIndex: false, forceReloadManifest: false });
        if (typeof navigator === 'undefined' || navigator.onLine !== false) {
          try {
            const resp = await fetch(new Request('./asset_manifest.json', { cache: 'no-store' }));
            if (resp && resp.status === 200) {
              const fresh = await resp.json();
              const freshRev = (fresh && typeof fresh.manifestRevision === 'string' && fresh.manifestRevision)
                || (fresh && typeof fresh.version === 'string' && fresh.version)
                || FALLBACK_VERSION;
              if (freshRev !== spec.revision) {
                spec = await loadManifestSpec({ reloadIndex: true, forceReloadManifest: true });
                cachedSpecPromise = Promise.resolve(spec);
              }
            }
          } catch {
            // Keep existing cached spec when offline or manifest fetch fails
          }
        }
        const status = await verifyCacheStorage(spec.cacheName, spec.coreUrls, spec.version);
        await broadcastOfflineStatus(status, event.source || null);
      })()
    );
  }
});

function isOptionalMediaPipeRequest(pathname) {
  return pathname.includes('/mediapipe/') || pathname.endsWith('.wasm') || pathname.endsWith('.task');
}

function isNetworkOnlyPath(pathname) {
  return pathname.startsWith('/api/');
}

async function resolveActiveCacheName() {
  try {
    const spec = await loadManifestSpec();
    return spec.cacheName;
  } catch {
    return `${CACHE_PREFIX}${FALLBACK_VERSION}`;
  }
}

async function matchFromCache(cache, request) {
  const hit = await cache.match(request);
  if (hit) return hit;
  if (request.mode === 'navigate' || request.url.includes('?')) {
    return cache.match(request, { ignoreSearch: true });
  }
  return undefined;
}

async function matchActiveOrLkg(request, cacheName) {
  const active = await caches.open(cacheName);
  const hit = await matchFromCache(active, request);
  if (hit) return hit;
  if (await caches.has(LKG_NAME)) {
    const lkg = await caches.open(LKG_NAME);
    const lkgHit = await matchFromCache(lkg, request);
    if (lkgHit) return lkgHit;
  }
  return undefined;
}

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  const pathname = url.pathname;

  // Network-only API / LAN relay endpoints must never be cached or intercepted.
  if (isNetworkOnlyPath(pathname)) return;

  // Optional MediaPipe / WASM / Task models: cache-first in separate optional cache with network fallback.
  if (isOptionalMediaPipeRequest(pathname)) {
    event.respondWith(
      (async () => {
        const optCache = await caches.open(OPTIONAL_CACHE_NAME);
        const cached = await optCache.match(event.request);
        if (cached) return cached;
        const resp = await fetch(event.request);
        if (resp && resp.status === 200 && resp.type === 'basic') {
          await optCache.put(event.request, resp.clone());
        }
        return resp;
      })()
    );
    return;
  }

  // Static 3D GLB binaries: active cache -> network fetch (caching only HTTP 200) -> LKG fallback only on fetch failure.
  if (pathname.endsWith('.glb')) {
    event.respondWith(
      (async () => {
        const cacheName = await resolveActiveCacheName();
        const active = await caches.open(cacheName);
        const hit = await matchFromCache(active, event.request);
        if (hit) return hit;
        try {
          const resp = await fetch(event.request);
          if (resp && resp.status === 200 && resp.type === 'basic') {
            await active.put(event.request, resp.clone());
          }
          return resp;
        } catch (err) {
          if (await caches.has(LKG_NAME)) {
            const lkg = await caches.open(LKG_NAME);
            const lkgHit = await matchFromCache(lkg, event.request);
            if (lkgHit) return lkgHit;
          }
          throw err;
        }
      })()
    );
    return;
  }

  // App-shell (HTML/JS/CSS/JSON): network-first with verified active -> LKG offline fallback.
  event.respondWith(
    (async () => {
      const cacheName = await resolveActiveCacheName();
      try {
        const resp = await fetch(event.request);
        if (resp && resp.status === 200 && resp.type === 'basic') {
          const copy = resp.clone();
          const cache = await caches.open(cacheName);
          await cache.put(event.request, copy);
        }
        return resp;
      } catch {
        const fallback = await matchActiveOrLkg(event.request, cacheName);
        if (fallback) return fallback;
        throw new Error(`Offline miss for ${url.pathname}`);
      }
    })()
  );
});
