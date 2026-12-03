// Makes Nezal Projects installable ("Add to Home Screen") and lets it open without internet.
// Here only the app's own files are kept (the page and its scripts, styles and icons). The person's own answers
// from /api are kept by the app itself (core/sync.ts), in this browser's storage, and wiped when they sign out.
// Online, the page always comes fresh from the server; offline, the last copy opens.
const CACHE = 'nezal-projects-app-v1';
const SHELL = '/index.html';

// The page and every script and style it names, so the very first visit is enough to open it offline later.
async function keepShell() {
  const cache = await caches.open(CACHE);
  const response = await fetch(SHELL, { cache: 'no-cache' });
  if (!response.ok) return;
  const html = await response.clone().text();
  await cache.put(SHELL, response);
  const files = [...html.matchAll(/(?:src|href)="([^"]+\.(?:js|css|webmanifest|png|svg|ico))"/g)]
    .map((m) => new URL(m[1], self.location.origin))
    .filter((u) => u.origin === self.location.origin)
    .map((u) => u.pathname);
  await Promise.all(files.map((f) => cache.add(f).catch(() => undefined)));
}

self.addEventListener('install', (event) => {
  event.waitUntil(keepShell().catch(() => undefined).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((n) => n.startsWith('nezal-projects-') && n !== CACHE).map((n) => caches.delete(n))))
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
