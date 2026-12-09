// Service worker Kho Truyện — lưu sẵn trên máy để mở app tức thì, truyện đã đọc mở lại được cả khi mất mạng.
// - Khung web (html/js/css/icon) + stories.json: trả bản đã lưu NGAY, tải bản mới ở nền; bản mới khác ⇒ báo trang
//   "Có bản cập nhật" (chạm để tải lại)
// - File truyện (Truyện/...): trả bản đã lưu ngay + tải lại ở nền; giữ tối đa STORY_MAX truyện mở gần nhất
// - KHÔNG đụng: giọng đọc TTS (Google / proxy 9999), GitHub Gist (đồng bộ lịch sử)
const SHELL = 'kho-shell-v1';
const STORY = 'kho-story-v1';
const STORY_MAX = 40;
const SHELL_FILES = ['./', 'index.html', 'ui.css', 'icons.js', 'library.js', 'reader.js', 'history.js', 'media.js', 'ireader.js', 'imt.js', 'reels.js', 'web.js', 'vplayer.js', 'vplayer.css', 'media.css', 'manifest.json', 'icons/icon-192.png', 'stories.json'];

self.addEventListener('install', (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).catch(() => {}));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(Promise.all([
    self.clients.claim(),
    caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL && k !== STORY && k !== THUMB).map((k) => caches.delete(k)))),
  ]));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET' || req.headers.has('range')) return;
  const url = new URL(req.url);
  if (url.origin === self.location.origin) {
    const isStory = decodeURIComponent(url.pathname).includes('/Truyện/');
    e.respondWith(staleWhileRevalidate(e, req, isStory ? STORY : SHELL, isStory));
  } else if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    e.respondWith(cacheFirst(req, SHELL));
  } else if (url.pathname === '/media/thumb' && req.mode === 'cors') {
    e.respondWith(thumbCache(e, req, url));
  }
});

// Ảnh bìa thu nhỏ (media.js mPT): khoá theo nguồn + link ảnh gốc, BỎ host tunnel + mã khoá ⇒ link tunnel đổi (mỗi lần bật lại
// server điện thoại) vẫn dùng lại được; giữ tối đa THUMB_MAX ảnh. Chỉ lưu response CORS (ảnh opaque Chrome tính ~7MB/ảnh vào hạn mức).
const THUMB = 'kho-thumb-v1';
const THUMB_MAX = 4000;
let thumbPuts = 0;
async function thumbCache(e, req, url) {
  const cache = await caches.open(THUMB);
  const key = new Request(self.location.origin + '/__thumb?' + new URLSearchParams({ s: url.searchParams.get('s') || '', u: url.searchParams.get('u') || '' }));
  const hit = await cache.match(key);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok && res.type === 'cors' && (res.headers.get('content-type') || '').startsWith('image/')) {
    e.waitUntil(cache.put(key, res.clone()).then(() => { if (++thumbPuts % 200 === 0) return trimTo(cache, THUMB_MAX); }));
  }
  return res;
}
async function trimTo(cache, max) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - max; i++) await cache.delete(keys[i]);
}

// Trả bản đã lưu ngay (nếu có), đồng thời tải bản mới ⇒ lưu lại; chưa lưu ⇒ chờ mạng
async function staleWhileRevalidate(e, req, cacheName, isStory) {
  const cache = await caches.open(cacheName);
  const key = isStory ? req : new Request(req.url.split('?')[0]); // khung web: bỏ ?t=... để dùng chung 1 bản lưu
  const cached = await cache.match(key);
  const fresh = fetch(req).then(async (res) => {
    if (res.ok && res.type === 'basic') {
      await cache.put(key, res.clone());
      if (isStory) trim(cache);
      else if (cached && changed(cached, res)) notify();
    }
    return res;
  }).catch(() => null);
  if (cached) {
    e.waitUntil(fresh);
    return cached;
  }
  return (await fresh) || new Response('Mất mạng và chưa lưu sẵn trang này', { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}

async function cacheFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(req);
  if (cached) return cached;
  const res = await fetch(req);
  if (res.ok || res.type === 'opaque') cache.put(req, res.clone());
  return res;
}

// Bản mới khác bản đã lưu? (GitHub Pages gửi ETag / Last-Modified)
function changed(a, b) {
  const ea = a.headers.get('etag'), eb = b.headers.get('etag');
  if (ea && eb) return ea !== eb;
  const la = a.headers.get('last-modified'), lb = b.headers.get('last-modified');
  return !!(la && lb && la !== lb);
}

// Báo trang có bản mới (tối đa 1 lần / 10s: nhiều file cùng đổi chỉ báo 1 lần; trước chỉ báo 1 lần cả đời service worker
// ⇒ push lần 2 không báo nữa)
let notifiedAt = 0;
async function notify() {
  if (Date.now() - notifiedAt < 10000) return;
  notifiedAt = Date.now();
  for (const c of await self.clients.matchAll()) c.postMessage({ type: 'update' });
}

// Trang nhờ kiểm bản mới (iPhone quay lại app ghim mà không tải lại trang): tải lại khung web + stories.json, khác ⇒ báo
self.addEventListener('message', (e) => {
  if (!e.data || e.data.type !== 'check') return;
  e.waitUntil((async () => {
    const cache = await caches.open(SHELL);
    let diff = false;
    await Promise.all(SHELL_FILES.map(async (f) => {
      try {
        const key = new Request(new URL(f, self.location).href);
        const cached = await cache.match(key);
        const res = await fetch(key, { cache: 'no-cache' });
        if (!res.ok) return;
        if (cached && changed(cached, res)) diff = true;
        await cache.put(key, res);
      } catch (err) { /* mất mạng ⇒ thôi */ }
    }));
    if (diff) notify();
  })());
});

// Giữ STORY_MAX truyện mở gần nhất (mỗi lần mở / tải lại ⇒ lên cuối hàng)
async function trim(cache) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - STORY_MAX; i++) await cache.delete(keys[i]);
}
