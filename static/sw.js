/* MangaShelf service worker: keeps your collection readable without connection. */
const VERSION = "ms-v2";
const SHELL = `${VERSION}-shell`;
const PAGES = "ms-pages";        // pages you can open offline (cleared on logout)
const IMAGES = "ms-images";      // covers, capped in size
const MAX_IMAGES = 500;
const SHELL_FILES = [
  "/offline/",
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/vendor/htmx-2.0.4.min.js",
  "/static/img/icon-192.png",
];
const NEVER_CACHE = ["/cuenta/", "/admin/", "/sugerencias/", "/importar/", "/escanear/", "/regalos/"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.endsWith("-shell") && k !== SHELL).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function cacheablePage(url) {
  return url.origin === self.location.origin && !NEVER_CACHE.some((p) => url.pathname.startsWith(p));
}

async function trimImages() {
  const cache = await caches.open(IMAGES);
  const keys = await cache.keys();
  for (const key of keys.slice(0, Math.max(0, keys.length - MAX_IMAGES))) await cache.delete(key);
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  // Pages: network first (always fresh when online), saved copy when offline.
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok && cacheablePage(url) && !res.redirected) {
            const copy = res.clone();
            caches.open(PAGES).then((c) => c.put(req, copy));
          }
          return res;
        })
        .catch(async () => (await caches.match(req, { ignoreVary: true })) || caches.match("/offline/"))
    );
    return;
  }

  // App files: network first so a new stylesheet or script shows up straight away; the cached copy is for offline.
  if (url.origin === self.location.origin && url.pathname.startsWith("/static/")) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(req, copy)); }
          return res;
        })
        .catch(() => caches.match(req))
    );
    return;
  }

  // Covers from publishers: show the saved one instantly, refresh it in the background.
  if (req.destination === "image" && url.origin !== self.location.origin) {
    event.respondWith(
      caches.open(IMAGES).then(async (cache) => {
        const hit = await cache.match(req);
        const network = fetch(req).then((res) => {
          if (res.ok || res.type === "opaque") cache.put(req, res.clone()).then(trimImages);
          return res;
        }).catch(() => hit);
        return hit || network;
      })
    );
  }
});

// The page asks us to save a list of URLs (your collection) or to forget everything (logout).
self.addEventListener("message", (event) => {
  const { type, urls } = event.data || {};
  if (type === "save-for-offline" && Array.isArray(urls)) {
    event.waitUntil(
      caches.open(PAGES).then(async (cache) => {
        let saved = 0;
        for (const u of urls) {
          try {
            const res = await fetch(u, { credentials: "same-origin" });
            if (res.ok && !res.redirected) { await cache.put(u, res); saved++; }
          } catch (e) { /* offline or failed: skip */ }
        }
        const clients = await self.clients.matchAll();
        clients.forEach((c) => c.postMessage({ type: "offline-saved", saved }));
      })
    );
  }
  if (type === "logout") {
    event.waitUntil(Promise.all([caches.delete(PAGES), caches.delete(IMAGES)]));
  }
});
