const CACHE_NAME = "bloom-shell-owl-v7";
const SHELL_FILES = [
  "/static/css/style.css",
  "/static/css/pastel.css?v=1",
  "/static/js/main.js",
  "/static/js/offline-notes.js",
  "/static/manifest.json?v=owl7",
  "/static/bloom-180.png?v=owl7",
  "/static/bloom-192.png?v=owl7",
  "/static/bloom-512.png?v=owl7",
  "/static/offline.html"
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) =>
    cache.addAll(SHELL_FILES.map(url => new Request(url, {cache: "reload"})))
  ).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(
      keys.filter((key) => key.startsWith("bloom-shell-") && key !== CACHE_NAME)
        .map((key) => caches.delete(key))
    )).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // Public static assets only. Authenticated pages, APIs, uploads and reset pages
  // are always network-only and are never written into the shared shell cache.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      fetch(request).then((response) => {
        if (response.ok && response.type === "basic") {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      }).catch(async () => (await caches.match(request)) || Response.error())
    );
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(fetch(request).then(response => {
      if ([502, 503, 504].includes(response.status)) throw new Error("Temporarily unavailable");
      return response;
    }).catch(async () => {
      const offlinePage = await caches.match("/static/offline.html");
      return offlinePage || new Response("You are offline.", {
        status: 503,
        headers: { "Content-Type": "text/plain; charset=utf-8" }
      });
    }));
  }
});
