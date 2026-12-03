// Generated for a single build. Cache ONLY public application-shell assets.
const CACHE = __CACHE_NAME__;
const ASSETS = __ASSETS__;
const allowed = new Set(
  ASSETS.map((path) => new URL(path, self.location.origin).href),
);
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(ASSETS)));
  // Wait for the user's explicit update action; never interrupt an open chat.
});
self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys())
        if (name.startsWith("catchat-shell-") && name !== CACHE)
          await caches.delete(name);
      await self.clients.claim();
    })(),
  );
});
self.addEventListener("message", (event) => {
  if (event.data?.type === "ACTIVATE_UPDATE") self.skipWaiting();
});
self.addEventListener("fetch", (event) => {
  const request = event.request,
    url = new URL(request.url);
  if (
    request.method !== "GET" ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/") ||
    url.pathname === "/version.json"
  )
    return;
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => (await caches.open(CACHE)).match("/")),
    );
  } else if (allowed.has(url.href)) {
    event.respondWith(
      (async () =>
        (await (await caches.open(CACHE)).match(request)) || fetch(request))(),
    );
  }
});
self.addEventListener('notificationclick',event=>{
  event.notification.close();
  event.waitUntil((async()=>{const pages=await self.clients.matchAll({type:'window',includeUncontrolled:true});if(pages.length)return pages[0].focus();return self.clients.openWindow('/');})());
});
