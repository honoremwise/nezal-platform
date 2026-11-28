// Makes this Nezal application installable on phones and computers ("Add to Home Screen").
// Nothing is kept offline: every page and answer still comes from the server, always up to date.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
