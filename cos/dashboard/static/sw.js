/* COS service worker.
   Caches the app shell so the dashboard installs and opens instantly / offline.
   API and WebSocket traffic is ALWAYS live — never cached — because it is
   real-time run data and may target a remote engine. */

const CACHE = "cos-shell-v2";
const SHELL = [
  "/",
  "/static/style.css",
  "/static/app.js",
  "/static/manifest.webmanifest",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Never intercept API/WebSocket or cross-origin engine calls — always live.
  if (url.pathname.startsWith("/api/") ||
      url.pathname.startsWith("/ws") ||
      url.origin !== self.location.origin) {
    return;
  }

  // App shell: cache-first, fall back to network, then to cached "/" offline.
  event.respondWith(
    caches.match(event.request).then((hit) =>
      hit || fetch(event.request).catch(() => caches.match("/")))
  );
});
