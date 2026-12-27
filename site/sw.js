// Service worker: lets the site be installed on a phone's home screen and still open without internet.
//
// How it works, in plain words:
//  - Online, every page and data file (stats.json, categories.json, ...) is loaded fresh from the
//    internet as usual, and a copy is saved on the phone.
//  - If loading fails, it tries two more times, because a phone's connection often needs a second to wake up.
//  - Offline, the saved copy is used instead, so you can still look up words and play the games
//    with the last data the phone saw.
//  - stats.json (the word list) and the PDF only use the saved copy when the device says it is offline.
//    If it is online but loading keeps failing, they show an error instead of quietly showing old words.
//  - The main pages and stats.json are saved right when the site is installed, so they work offline
//    even if they were never opened. Other files (like the PDF) are saved the first time they're opened.
//  - Anything from other websites (GitHub API, raw.githubusercontent.com) is never saved.
// Bump VERSION only if the saving logic itself changes; normal site updates don't need it.

const VERSION = 'v2';   // v2 (Dec 26, 2026): retries, and no old word list or PDF while online
const CACHE = 'unicyclist-' + VERSION;
const CORE = [
  './', 'index.html', 'wiktionary.html', 'wordle.html', 'connections.html', 'strands.html', 'crossword.html',
  'stats.json', 'categories.json', 'picks.json', 'crosswords.json', 'puzzle-rules.js', 'locked-token.js',
  'manifest.webmanifest', 'icons/icon-192.png',
];

self.addEventListener('install', event => {
  // Save the core files one by one, so one missing file doesn't stop the rest.
  event.waitUntil(caches.open(CACHE).then(cache =>
    Promise.all(CORE.map(url => cache.add(new Request(url, { cache: 'reload' })).catch(() => {})))));
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  // Remove saved copies from older versions of this file.
  event.waitUntil(caches.keys().then(keys =>
    Promise.all(keys.filter(k => k.startsWith('unicyclist-') && k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

const wait = ms => new Promise(done => setTimeout(done, ms));

// Always checks with the website for the newest version, and tries up to 3 times.
async function loadFresh(req) {
  for (const delay of [500, 1500, 0]) {
    try {
      return await (req.headers.has('range') ? fetch(req) : fetch(req, { cache: 'no-cache' }));
    } catch (err) {
      if (!delay || !navigator.onLine) throw err;
      await wait(delay);
    }
  }
}

self.addEventListener('fetch', event => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== location.origin) return;   // other websites: normal behavior
  // Pages add "?x=123" to skip the browser cache; save under the plain address so offline finds it.
  const key = url.origin + url.pathname;
  event.respondWith(
    loadFresh(req).then(res => {
      if (res.status === 200) {
        const copy = res.clone();
        caches.open(CACHE).then(cache => cache.put(key, copy));
      }
      return res;
    }).catch(async () => {
      if (navigator.onLine && /\/(stats\.json|dictionary\.pdf)$/.test(url.pathname)) {
        return new Response('Could not load the latest version. Check your connection and refresh.',
                            { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
      }
      const cache = await caches.open(CACHE);
      return (await cache.match(key)) || (await cache.match(req, { ignoreSearch: true })) ||
             (req.mode === 'navigate' ? await cache.match(new URL('index.html', location.href).href) : undefined) ||
             new Response('Offline, and this page has not been saved on this device yet.',
                          { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
    })
  );
});
