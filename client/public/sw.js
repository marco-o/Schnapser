// The site's service worker (registered by src/main.tsx in a built client),
// which makes it installable as an app. It never touches the API, the
// table sockets or anything but GET: pages come from the network, with the
// last index.html as the fallback offline; the hashed build files come from
// the cache once fetched, and cards, suit signs and icons from the cache
// while a fresh copy is fetched for next time. Bump VERSION to drop the old
// caches.

const VERSION = 'v1';
const CACHE = `schnaps-${VERSION}`;
const HASHED = ['/assets/'];
const ART = ['/cards/', '/suits/', '/icons/'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.add('/')).then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((key) => key.startsWith('schnaps-') && key !== CACHE).map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== 'GET' ||
    url.origin !== location.origin ||
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/ws/')
  ) {
    return;
  }
  if (request.mode === 'navigate') {
    event.respondWith(fromNetwork(request));
  } else if (HASHED.some((prefix) => url.pathname.startsWith(prefix))) {
    event.respondWith(fromCache(request));
  } else if (ART.some((prefix) => url.pathname.startsWith(prefix))) {
    event.respondWith(fromCacheThenRefresh(event, request));
  }
});

// A page: the network's (the client's routes all serve index.html, kept as
// '/'), else the cached index.html.
async function fromNetwork(request) {
  try {
    const response = await fetch(request);
    if (response.ok && response.headers.get('content-type')?.startsWith('text/html')) {
      const cache = await caches.open(CACHE);
      await cache.put('/', response.clone());
    }
    return response;
  } catch (error) {
    const cached = await caches.match('/');
    if (cached) return cached;
    throw error;
  }
}

// A file that never changes under its name: the cached copy, else the
// network's, kept.
async function fromCache(request) {
  const cached = await caches.match(request);
  return cached ?? fetchAndKeep(request);
}

// Art that may be redrawn under the same name: the cached copy at once (the
// network's when there is none), and the network's kept for next time.
async function fromCacheThenRefresh(event, request) {
  const cached = await caches.match(request);
  const fresh = fetchAndKeep(request);
  if (!cached) return fresh;
  event.waitUntil(fresh.catch(() => undefined));
  return cached;
}

async function fetchAndKeep(request) {
  const response = await fetch(request);
  if (response.ok) {
    const cache = await caches.open(CACHE);
    await cache.put(request, response.clone());
  }
  return response;
}
