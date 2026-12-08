// The service worker: a small script the browser keeps running in the
// background for this site, once the app is installed (or visited).
// It sits between the app and the internet and decides what to do with
// each request. Ours does two things:
//   1. Pictures, icons and other /static/ files: kept in a cache on the
//      phone, so the app opens faster.
//   2. Pages: always fetched fresh from the server (prices, carts and
//      orders must be up to date). If there's no internet, the saved
//      "You're offline" page is shown instead of the browser's error.
//
// It's served at /sw.js (not /static/sw.js) so it can look after every
// page of the site. Change VERSION whenever this file or the cached files
// change, so phones throw away the old cache.

const VERSION = "v1";
const CACHE = `flask-hello-${VERSION}`;
const SAVE_ON_INSTALL = [
  "/offline",
  "/static/icons/icon-192.png",
  "/static/images/members.jpg",
];

// Installing: save the offline page and a few files straight away.
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(SAVE_ON_INSTALL))
      .then(() => self.skipWaiting())   // start working without waiting
  );
});

// Activating: delete caches from older versions.
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(
        names.filter((name) => name !== CACHE).map((name) => caches.delete(name))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);

  // Only plain GETs on our own site. Forms (POST), Stripe, Google Fonts
  // and book covers from other sites are left to the browser as normal.
  if (request.method !== "GET" || url.origin !== self.location.origin) {
    return;
  }

  // Opening a page: the network first, the offline page if that fails.
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match("/offline")));
    return;
  }

  // Static files: the cached copy if there is one, otherwise download
  // it and keep a copy for next time.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then((saved) => saved || fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      }))
    );
  }
});
