const CACHE_NAME = "smartmed-web-shell-v1";
const SHELL_ASSETS = [
  "/dashboard/",
  "/dashboard/index.html",
  "/dashboard/styles.css",
  "/dashboard/app.js",
  "/dashboard/manifest.webmanifest",
  "/dashboard/icon-192.png",
  "/dashboard/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") {
    return;
  }
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) {
    return;
  }
  // Never intercept live API calls, SSE event streams, or legacy upload/history endpoints.
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname === "/upload" ||
    url.pathname === "/history"
  ) {
    return;
  }
  if (!url.pathname.startsWith("/dashboard")) {
    return;
  }

  // Network-First for dashboard shell assets so updates always appear immediately.
  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.ok && resp.type === "basic") {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, clone)).catch(() => {});
        }
        return resp;
      })
      .catch(() => caches.match(req).then((cached) => cached || caches.match("/dashboard/")))
  );
});
