// Makes Nezal POS installable ("Add to Home Screen") and lets the till open without internet.
// Only the app's own files are kept on the device (the page and its scripts, styles and icons), never any
// business data or server answers: /api and /auth always go to the server. Online, the page always comes
// fresh from the server; offline, the last copy opens and the till sells from its own product list.
const CACHE = 'nezal-pos-app-v2';
const SHELL = '/index.html';

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(SHELL)).catch(() => undefined).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((n) => n.startsWith('nezal-pos-') && n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/auth/') || url.pathname === '/sw.js') return;

  if (request.mode === 'navigate') {
    // The page: from the server when online (and kept), the kept copy when not.
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok && response.type === 'basic') {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(SHELL, copy));
          }
          return response;
        })
        .catch(() => caches.match(SHELL).then((kept) => kept || Response.error())),
    );
    return;
  }

  if (/\.(js|css|woff2?|svg|png|ico|webmanifest)$/.test(url.pathname)) {
    // Built files have a hash in their name and never change: the kept copy, else the server (and keep it).
    event.respondWith(
      caches.match(request).then((kept) => kept || fetch(request).then((response) => {
        if (response.ok && response.type === 'basic') {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      })),
    );
  }
});
