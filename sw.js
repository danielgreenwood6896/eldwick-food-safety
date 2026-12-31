// Network-first, scoped to this application's path. Never delete another app's caches.
const CACHE = 'eldwick-food-safety-v3';
const FILES = ['./','index.html','css/app.css','js/app.js','js/config.js','js/db.js','js/demo.js','js/sites.js','manifest.webmanifest','icon-192.png','icon-512.png','eldwick-logo.webp'];
self.addEventListener('install', event => event.waitUntil(
  caches.open(CACHE).then(cache => cache.addAll(FILES.map(path => new Request(path, {cache:'reload'}))))
    .then(() => self.skipWaiting())
));
self.addEventListener('activate', event => event.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('eldwick-food-safety-') && key !== CACHE).map(key => caches.delete(key))))
    .then(() => self.clients.claim())
));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin || !url.pathname.startsWith(new URL(self.registration.scope).pathname)) return;
  event.respondWith(fetch(event.request, {cache:'no-store'}).then(response => {
    if (response.ok) { const copy = response.clone(); event.waitUntil(caches.open(CACHE).then(cache => cache.put(event.request, copy))); }
    return response;
  }).catch(async () => {
    const cache = await caches.open(CACHE);
    return (await cache.match(event.request, {ignoreSearch:true})) || (event.request.mode === 'navigate' ? await cache.match('index.html') : undefined) || Response.error();
  }));
});
