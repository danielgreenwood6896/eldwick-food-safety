// Network-first. Cache only this application; never delete other apps' caches.
const CACHE = 'eldwick-food-safety-v2';
const FILES = ['./','index.html','css/app.css','js/app.js','js/config.js','js/db.js','js/demo.js','js/sites.js','manifest.webmanifest','icon-192.png','icon-512.png','eldwick-logo.webp'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('eldwick-food-safety-') && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || new URL(e.request.url).origin !== self.location.origin) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const copy = r.clone(); e.waitUntil(caches.open(CACHE).then(c => c.put(e.request, copy))); } return r; }).catch(() => caches.open(CACHE).then(c => c.match(e.request, {ignoreSearch:true})).then(r => r || caches.open(CACHE).then(c => c.match('index.html')))));
});
