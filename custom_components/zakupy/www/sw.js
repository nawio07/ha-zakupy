/* Service worker Zakupy — cache powłoki aplikacji (dane idą przez WebSocket). */
const CACHE = "zakupy-__VERSION__";
const SHELL = ["/zakupy/", "/zakupy/app.js?v=__VERSION__", "/zakupy/styles.css?v=__VERSION__",
  "/zakupy/manifest.webmanifest", "/zakupy/icons/icon-192.png", "/zakupy/icons/apple-touch-icon.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("zakupy-") && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith("/zakupy/")) return;
  // HTML: najpierw sieć (świeża wersja), offline → cache
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).then((r) => {
      const copy = r.clone(); caches.open(CACHE).then((c) => c.put("/zakupy/", copy)); return r;
    }).catch(() => caches.match("/zakupy/")));
    return;
  }
  // zasoby: cache, w tle odświeżenie
  e.respondWith(caches.match(e.request).then((hit) => {
    const net = fetch(e.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
      return r;
    }).catch(() => hit);
    return hit || net;
  }));
});
