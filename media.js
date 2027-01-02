// Mode Video + Hình ảnh của Kho Truyện (2026-12-07) — giao diện / cách xem theo Local Cinema (public/app.js).
// Drive chết ⇒ không còn file: chỉ có LINK media (tool zzz/Python/_media_link lấy về), story_server.py (cổng 9999)
// trả danh mục + làm proxy (gắn Referer / cookie nguồn, viết lại m3u8). Không dò được server ⇒ ẩn 2 nút mode.
// Route: #/video?f=&q=&g=&sort=&page=&seed=&only=   #/video/watch/<id>   #/video/history?tab=   #/video/fav?s=<nguồn>
//        #/img?...   #/img/manga/<id> (chi tiết truyện chia chương)   #/img/view/<id>?c=<chương>&p=<trang>
//        #/img/history   #/img/fav     (trình đọc + trang chi tiết: ireader.js)
// Lịch sử dùng chung hist (history.js, đồng bộ Gist): khoá "m:<id>" = { pos: giây / số trang, d: tổng, t: lúc lưu },
// yêu thích "fav:m:<id>" (phim nhiều tập: "fav:m:drama:<nguồn>:<mã bộ>" — chung cả bộ).
// GitHub Pages (https) ⇒ dò server trên CHÍNH máy đang mở (127.0.0.1 — Chrome / Edge / Firefox cho trang https gọi localhost);
// điện thoại mở link Pages ⇒ dùng link Cloudflare Tunnel (_Tool/10. Mo Video Anh cho dien thoai.bat ⇒ tunnel.py ghi
// {url, key} vào Gist đồng bộ lịch sử; history.js đọc ⇒ mServerSet). Qua tunnel mọi lời gọi phải kèm ?k=<mã khoá>.
const MLOCAL = location.protocol === 'https:' ? 'http://127.0.0.1:9999' : `http://${location.hostname || '127.0.0.1'}:9999`;
// Web mở thẳng từ server (điện thoại qua Tailscale: http://100.x:9999, story_server WebHandler) ⇒ API cùng gốc, không mã khoá,
// không cần link tunnel trong Gist (2026-12-09)
const M_SELF = MLOCAL === location.origin;
let MAPI = MLOCAL, MKEY = '';
const mK = (sep) => (MKEY ? `${sep}k=${encodeURIComponent(MKEY)}` : '');
const mU = (path) => MAPI + path + mK(path.includes('?') ? '&' : '?');
const mP = (src, url) => (url ? `${MAPI}/m?s=${encodeURIComponent(src)}&u=${encodeURIComponent(url)}${mK('&')}` : '');
// Ảnh bìa trên thẻ: server thu nhỏ WebP ~360px + lưu đĩa (media_proxy _thumb) ⇒ nhẹ hơn 5–10× so với ảnh gốc qua tunnel
const mPT = (src, url) => (url ? `${MAPI}/media/thumb?s=${encodeURIComponent(src)}&u=${encodeURIComponent(url)}${mK('&')}` : '');

// SubViet trong khung javcc (/media/frame, sandbox không có localStorage) ⇒ cài đặt + bản dịch lưu ở đây, khoá 'sv:<khoá GM>'.
// Khung hỏi {svget} lúc mở ⇒ gửi cài đặt + bản dịch của đúng phim đó; {svset:[khoá, giá trị|null]} ⇒ lưu / xoá.
// Bản dịch (cues2:<mã>) giữ 30 phim gần nhất; đầy bộ nhớ ⇒ bỏ phim cũ nhất rồi thử lại.
addEventListener('message', (e) => {
  const f = document.querySelector('iframe.mframe'), d = e.data;
  if (!f || e.source !== f.contentWindow || !d || typeof d !== 'object') return;
  const P = 'sv:', ORD = 'svOrder';
  const order = () => { try { return JSON.parse(localStorage.getItem(ORD)) || []; } catch (_) { return []; } };
  if (d.svget) {
    const o = {}, mine = 'cues2:' + (f.dataset.code || '');
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (!k.startsWith(P) || (k.startsWith(P + 'cues2:') && k !== P + mine)) continue;
      try { o[k.slice(P.length)] = JSON.parse(localStorage.getItem(k)); } catch (_) {}
    }
    f.contentWindow.postMessage({ svdata: o }, '*');
  } else if (Array.isArray(d.svset) && typeof d.svset[0] === 'string' && d.svset[0].length < 200) {
    const [k, v] = d.svset, isCue = k.startsWith('cues2:');
    if (v == null) { localStorage.removeItem(P + k); return; }
    let ord = isCue ? [...order().filter((x) => x !== k), k] : order();
    const drop = (n) => { for (const x of ord.splice(0, n)) localStorage.removeItem(P + x); };
    if (ord.length > 30) drop(ord.length - 30);
    for (let i = 0; i < 10; i++) {
      try { localStorage.setItem(P + k, JSON.stringify(v)); break; } catch (_) { if (ord.length <= 1) break; drop(1); }
    }
    if (isCue) localStorage.setItem(ORD, JSON.stringify(ord));
  }
});

const M = {
  ok: false,          // server media trả lời /media/ping
  data: {},           // kind ⇒ { all, byId, tree }
  loading: {},        // kind ⇒ Promise
  loadAt: {},         // kind ⇒ lúc hỏi danh sách gần nhất
  sig: {},            // kind ⇒ dấu nội dung danh sách lần tải trước (không đổi ⇒ khỏi vẽ lại)
  etag: {},           // kind ⇒ ETag của danh sách đã giải mã (trùng ⇒ khỏi tải / giải mã lại)
  hp: null,           // LCPlayer đang mở
  vid: null,          // <video> đang mở
};
const mHash = (s) => { let h = 5381; for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0; return h >>> 0; };
const KINDS = {
  video: { base: '#/video', label: 'Video', unit: 'video', home: 'Video', allLabel: 'Tất cả video', resume: 'Lịch sử xem', empty: 'Chưa có video nào.' },
  img: { base: '#/img', label: 'Hình ảnh', unit: 'bộ', home: 'Hình ảnh', allLabel: 'Tất cả bộ ảnh', resume: 'Lịch sử đọc', empty: 'Chưa có bộ ảnh nào.' },
};
const M_SORTS = {
  video: { name: 'Tên A-Z', new: 'Mới nhất', old: 'Cũ nhất', views: 'Xem nhiều', likes: 'Thích nhiều', long: 'Dài nhất', short: 'Ngắn nhất', random: 'Ngẫu nhiên' },
  img: { name: 'Tên A-Z', new: 'Mới nhất', old: 'Cũ nhất', many: 'Nhiều ảnh', few: 'Ít ảnh', random: 'Ngẫu nhiên' },
};
// Cặp sắp xếp ngược chiều gộp thành 1 nút (anh Thai 2026-12-17: ảnh): nút hiện chiều đang chọn, bấm lần nữa ⇒ đảo chiều
const M_SORT_PAIR = { img: { new: 'old', many: 'few' }, video: { new: 'old', long: 'short' } };
const M_PER = { video: 24, img: 30 };
const SRC_NAME = { inwporn: 'inwporn', hentaivietsub: 'hentaivietsub', hentaivs: 'HentaiVS', pat: 'pat', x1hub: 'x1hub', taiav: 'taiav', vinahentai: 'vinahentai', buondua: 'BuonDua', twitter: 'Twitter', ehentai: 'E-Hentai', javcc: 'JavCC', javhdnow: 'JavHDNow' };

// ---- Tiện ích (giống app.js Local Cinema) ----
const mNorm = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/gi, 'd').toLowerCase();
const M_COLL = new Intl.Collator('vi', { numeric: true }), M_COLL_BASE = new Intl.Collator('vi', { numeric: true, sensitivity: 'base' });
const mNat = (a, b) => M_COLL.compare(a.title, b.title);
const M_SORTED = new WeakMap();
const mByName = (arr) => { let s = M_SORTED.get(arr); if (!s) M_SORTED.set(arr, (s = [...arr].sort(mNat))); return s; };
// Phim nhiều tập (huangguoai, anh Thai 2026-12-10): tập có drama + ep ⇒ danh sách gộp thành 1 thẻ bộ phim,
// trang xem có lưới chọn tập. M.data.video.eps: khoá bộ ⇒ [tập] xếp theo số tập.
// HentaiVS (2026-12-17): nguồn không có mã bộ, chỉ có tên bộ (series) + ep ⇒ lấy tên bộ làm mã (bỏ hoa thường, khoảng trắng,
// gạch nối, dấu !; mã hoá vì nằm trong thuộc tính HTML / khoá hist). Bộ chỉ có 1 tập ⇒ vẫn hiện như video thường.
const M_SERIES_SRC = new Set(['hentaivs']);
// hentaivs đổi tên miền (2026-12-28): danh mục giữ link .org (id tính từ link), lúc mở trang nguồn đổi sang .cam
const mPage = (u) => u && u.replace('://hentaivs.org/', '://hentaivs.cam/');
function mDramaFill(v) {
  if (v.drama || !v.series || !M_SERIES_SRC.has(v.src)) return;
  v.drama = encodeURIComponent(v.series.toLowerCase().replace(/[\s\-_!]+/g, ' ').trim());
  v.dname = v.series; v._ser = 1;
}
const mDramaKey = (v) => (v.drama ? v.src + ':' + v.drama : '');
// Tập mở khi bấm thẻ bộ: tập xem gần nhất (xem hết ⇒ tập kế), chưa xem tập nào ⇒ tập 1
function mDramaPick(eps) {
  let best = null, bt = 0;
  eps.forEach((x, i) => { const h = mH(x.id); if (h && !h.del && h.t > bt) { bt = h.t; best = i; } });
  if (best == null) return eps[0];
  return mDone(mH(eps[best].id)) && eps[best + 1] ? eps[best + 1] : eps[best];
}
function mDramaCollapse(list) {
  const seen = new Set(), out = [];
  for (const v of list) {
    const k = mDramaKey(v), eps = k && M.data.video?.eps.get(k);
    if (!eps || (v._ser && eps.length === 1)) { out.push(v); continue; }
    if (seen.has(k)) continue;
    seen.add(k);
    const rep = mDramaPick(eps);
    const upd = Math.max(...eps.map((x) => x.upd || 0)); // ngày phim ra tập mới (nguồn ghi) ⇒ sắp "Mới nhất" / "Cũ nhất"
    out.push({ ...rep, title: rep.dname || rep.title, dur: null, _dur: Math.max(...eps.map((x) => x.dur || 0)), views: Math.max(...eps.map((x) => x.views || 0)), likes: Math.max(...eps.map((x) => x.likes || 0)), at: Math.max(...eps.map((x) => x.at || 0)), upd: upd || rep.upd, _eps: eps, _rep: rep });
  }
  return out;
}
const M_SN = new WeakMap();
const mSearchNorm = (v) => { let n = M_SN.get(v); if (n === undefined) M_SN.set(v, (n = mNorm(v.title + ' ' + v.f + ' ' + (v.tags || []).join(' ') + ' ' + (v.authors || []).join(' ') + ' ' + (v.translators || []).join(' ') + ' ' + (v.series || '') + ' ' + [].concat(v.studio || []).join(' ')))); return n; };
function mDur(s) { if (s == null || !isFinite(s) || s <= 0) return '--:--'; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0'); }
// Ngày cập nhật ⇒ giây. Nguồn khác lưu số giây; vinahentai lưu chuỗi số ms ("1795068819509") hoặc ISO (trang danh sách)
// ⇒ trừ nhau ra NaN, sắp "Mới nhất" lộn xộn (lỗi 2026-12-07)
const mSec = (x) => { const n = Number(x); return n ? (n > 1e11 ? Math.floor(n / 1000) : n) : Math.floor((Date.parse(x) || 0) / 1000); };
const mDate = (sec) => (sec ? new Date(sec * 1000).toLocaleDateString('vi-VN') : '');
const mSeeded = (seed) => { let x = seed; return () => (x = (x * 16807) % 2147483647) / 2147483647; };
const mNewSeed = () => Math.floor(Math.random() * 2147483645) + 1;
// Tên hiển thị của thư mục: bỏ "_" đầu (thư mục e-hentai lấy từ Local Cinema: "_ManAI"…, anh Thai 2026-12-20).
// Chỉ đổi chữ hiện ra — đường dẫn (v.f, "mf:" / "mdir:" trong hist) giữ nguyên ⇒ bộ đã chuyển / thư mục tự tạo không lệch
const mSeg = (s) => capName(s.replace(/^_+(?=.)/, ''));
const mLast = (f) => mSeg(f.split('/').pop());
// v.fx = thư mục phụ: video nhiều diễn viên nằm ở thư mục của từng người (mFold). mAt: nằm đúng thư mục f; mIn: kể cả thư mục con
const mAt = (v, f) => v.f === f || !!v.fx?.includes(f);
const mIn = (v, f) => !f || v.f === f || v.f.startsWith(f + '/') || !!v.fx?.some((x) => x === f || x.startsWith(f + '/'));
const mFolderLink = (kind, f) => KINDS[kind].base + '?' + new URLSearchParams(f ? { f } : {});
const mThumb = (v) => mPT(v.src, v.thumb || v.cover);

// ---- Lịch sử / yêu thích / xem sau (trong hist của history.js) ----
const mH = (id) => histGet('m:' + id);
const mPct = (h) => (h && h.d ? Math.min(1, (h.pos || 0) / h.d) : 0);
// Xong = còn ≤ 5% và ≤ 60 giây (tối thiểu 10s) như Local Cinema; bộ ảnh: tới trang cuối
const mDone = (h) => !!(h && h.d && (h.img ? h.pos >= h.d - 1 : h.pos >= h.d - Math.min(60, Math.max(10, h.d * 0.05))));
const mPartial = (h) => !!(h && (h.img ? h.pos > 0 : h.pos > 5) && !mDone(h));
function mSave(id, pos, d, img = false) {
  if (!isFinite(pos) || !d) return;
  histSet('m:' + id, { pos, d, img: img || undefined });
}
const mFavOn = (id) => favOn('m:' + id);
// Ẩn khỏi danh sách: theo cùng khoá với ♡ (phim nhiều tập ẩn cả bộ)
const mHidOn = (v) => !!histGet('mh:' + mFavId(v));
function mHidSet(v, on) {
  if (on) histSet('mh:' + mFavId(v), { on: 1 }); else histDel(['mh:' + mFavId(v)]);
  mRefold(); mRoute();
}
// Phim nhiều tập: ♡ chung cả bộ (anh Thai 2026-12-17) — khoá hist "fav:m:drama:<nguồn>:<mã bộ>"; video / bộ ảnh khác: theo id
const mFavId = (v) => (v.drama ? 'drama:' + mDramaKey(v) : v.id);
// ♡ từng tập (bản cũ, hoặc máy khác chưa cập nhật đồng bộ về) ⇒ dồn vào ♡ của bộ. Bộ bị bỏ ♡ sau đó ⇒ không bật lại
function mFavMoveEps(byId) {
  let changed = false;
  for (const u of favList()) {
    const v = u.startsWith('m:') && byId.get(u.slice(2));
    if (!v || !v.drama) continue;
    const to = 'fav:m:' + mFavId(v), t = hist['fav:' + u].t, cur = hist[to];
    if (!cur || (!cur.on && (cur.t || 0) < t)) hist[to] = { on: true, t };
    hist['fav:' + u] = { on: false, t: Date.now() };
    changed = true;
  }
  if (!changed) return;
  lsSet('hist', JSON.stringify(hist));
  syncSoon();
  document.querySelectorAll('.mv [data-mt="fav"]').forEach((b) => b.classList.toggle('on', mFavOn(b.dataset.mk)));
}
// Nút ♡ trên header ⇒ trang Yêu thích lọc sẵn theo nguồn đang xem (src = tên thư mục gốc của nguồn; rỗng ⇒ tất cả)
const mFavHref = (kind, src, page) => {
  const p = new URLSearchParams();
  if (src) p.set('s', src);
  if (page && page !== 1) p.set('page', page); // page có thể là '__P__' (mẫu của ô nhảy trang, mPager)
  return KINDS[kind].base + '/fav' + (p.size ? '?' + p : '');
};
const mSrcOf = (v) => (v && v.f ? v.f.split('/')[0] : '');
function mToggle(type, id) {
  const on = favToggle('m:' + id);
  document.querySelectorAll(`.mv [data-mt="${type}"][data-mk="${id}"]`).forEach((b) => b.classList.toggle('on', on));
}
const mFavBtn = (id, cls = 'card-fav', label = '') => `<button class="mfav ${cls} ${mFavOn(id) ? 'on' : ''}" data-mt="fav" data-mk="${id}" aria-label="Yêu thích"><span class="heart">${icon('heart')}</span>${label}</button>`;
// Bấm tim nằm trong thẻ <a> ⇒ bắt ở pha capture để không chuyển trang
document.addEventListener('click', (e) => {
  const b = e.target.closest('.mv [data-mt]');
  if (!b) return;
  e.preventDefault(); e.stopPropagation();
  mToggle(b.dataset.mt, b.dataset.mk);
}, true);

// =====================================================================
// Dò server + tải danh mục
// =====================================================================
async function mTry(base, key, ms) {
  try {
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), ms);
    const r = await fetch(base + '/media/ping' + (key ? '?k=' + encodeURIComponent(key) : ''), { signal: ctl.signal, cache: 'no-store' });
    clearTimeout(t);
    const j = await r.json();
    return j && j.ok ? j : false;   // {ok, host…} — host: tên thiết bị chạy server (mHostLogo)
  } catch (e) { return false; }
}
// Logo "Kho Truyện" ⇒ tên thiết bị đang chạy server (anh Thai 2026-12-24: thai-pc / galaxy-a10…), phần sau dấu "-"
// tô màu nhấn như chữ "Truyện" cũ. Không có server ⇒ giữ "Kho Truyện".
function mHostLogo(host) {
  const a = document.querySelector('header .logo');
  if (!a) return;
  if (!host) { a.innerHTML = 'Kho<span>Truyện</span>'; a.title = ''; return; }
  const i = host.indexOf('-');
  a.innerHTML = i > 0 ? `${esc(host.slice(0, i))}<span>${esc(host.slice(i))}</span>` : `${esc(host)}`;
  a.title = 'Kho Truyện — máy chủ: ' + host;
}
// Link tunnel đã biết (lưu từ lần đồng bộ Gist trước): {url, key, t}
const mRemote = () => { try { const j = JSON.parse(lsGet('mServer')); return j && j.url ? j : null; } catch (e) { return null; } };
// Server nhận lịch sử (history.js): web mở từ chính server ⇒ server đó; còn lại ⇒ link tunnel
const mHistServer = () => (M_SELF ? { url: MLOCAL, key: '' } : mRemote());
// Điện thoại đã có link tunnel ⇒ khỏi dò 127.0.0.1 (Chrome Android mới hỏi quyền "mạng cục bộ", phiền mà vô ích)
const M_MOBILE = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
async function mPing() {
  const rem = mRemote();
  const [loc, ok] = await Promise.all([
    // Web mở từ chính server (M_SELF) ⇒ chờ lâu: lúc mới mở trang ping xếp hàng sau stories.json / danh sách video
    // (vài MB qua Tailscale) ⇒ quá 2,5s ⇒ báo nhầm "Chưa bật server" (2026-12-10, danh sách video ~10k tập)
    rem && M_MOBILE && !M_SELF ? false : mTry(MLOCAL, '', M_SELF ? 15000 : 2500),
    rem ? mTry(rem.url, rem.key, 8000) : false,
  ]);
  if (loc) { MAPI = MLOCAL; MKEY = ''; }               // máy đang chạy server ⇒ đi thẳng, nhanh hơn qua Cloudflare
  else if (ok) { MAPI = rem.url.replace(/\/+$/, ''); MKEY = rem.key || ''; }
  M.ok = !!(loc || ok);
  mHostLogo((loc || ok || {}).host || '');
  for (const b of ['vidBtn', 'audBtn', 'imgBtn', 'webBtn', 'ttBtn', 'mUpdBtn', 'mAddBtn', 'mHidBtn', 'mSchedBtn']) $(b).hidden = !M.ok;
  return M.ok;
}
let M_READY = mPing();
// history.js gọi khi đồng bộ Gist thấy file kho-truyen-server.json (link tunnel mới / đã tắt)
function mServerSet(info) {
  const old = mRemote();
  if ((old ? old.url + old.key : '') === (info && info.url ? info.url + info.key : '')) return;
  lsSet('mServer', JSON.stringify(info && info.url ? info : null));
  M.loading = {}; M.loadAt = {};
  M_READY = mPing().then((ok) => {
    if (ok && /^#\/(video|img)/.test(location.hash)) mRoute();
    return ok;
  });
}

// Danh sách cũ hơn 30s ⇒ hỏi lại server (ETag ⇒ không đổi thì rất nhẹ). App ghim trên điện thoại ít khi tải lại trang,
// giữ mãi bản đầu thì quét thêm link / sửa catalog không thấy.
function mLoad(kind) {
  if (M.loading[kind] && Date.now() - (M.loadAt[kind] || 0) < 30e3) return M.loading[kind];
  M.loadAt[kind] = Date.now();
  let et = null;
  // Lần đầu của phiên (2026-12-26): lấy NGAY bản trình duyệt đã lưu, dù cũ ⇒ mRoute gọi lại mLoad để hỏi bản mới ở nền.
  // Trước đây hôm nào A10 quét thêm link là lần mở đầu chờ tải lại 5–6,5 MB (6–11 giây)
  const first = !M.data[kind];
  return (M.loading[kind] = fetch(mU(`/media/list?kind=${kind}&f=2`), { cache: first ? 'force-cache' : 'no-cache' }).then((r) => {
    if (!r.ok) throw new Error('HTTP ' + r.status);
    // ETag trùng lần trước ⇒ danh sách không đổi: khỏi đọc / băm / giải mã lại ~25 MB (A10 mất 1–3 giây mỗi lần, anh Thai 2026-12-22).
    // Không đọc được ETag (qua tunnel khác gốc) ⇒ so dấu nội dung như cũ
    et = r.headers.get('ETag');
    if (et && M.data[kind] && M.etag[kind] === et) { r.body?.cancel().catch(() => {}); return null; }
    return r.text();
  }).then((txt) => {
    if (txt === null) return M.data[kind];
    // danh sách y hệt lần trước ⇒ giữ nguyên dữ liệu cũ (mRoute so .all để biết có cần vẽ lại không)
    // (có ETag mà khác lần trước ⇒ chắc chắn đã đổi ⇒ khỏi băm 25 MB)
    if (!et) {
      const sig = txt.length + ':' + mHash(txt);
      if (M.data[kind] && M.sig[kind] === sig) return M.data[kind];
      M.sig[kind] = sig;
    }
    const list = mUncol(JSON.parse(txt));
    for (const v of list) {
      if (v.src === 'hentaivs') v.page = mPage(v.page);
      if (v.folder) v.folder = M_DIR_ALIAS[v.src]?.[v.folder] || v.folder;
      v.f0 = [SRC_NAME[v.src] || v.src, v.folder].filter(Boolean).join('/');
      if (v.upd != null) v.upd = mSec(v.upd);
      mDramaFill(v);
    }
    if (kind === 'img') { mDupMark(list); for (const d of M_CN_DIRS) { const part = list.filter((v) => v.f0 === d); mCnDup(part); mCnSeries(part); } }
    if (kind === 'video') mJavDup(list);
    for (const v of list) { v.title = capName(v.title); if (v.dname) v.dname = capName(v.dname); } // sau mCnSeries: tên bộ (khoá thư mục) lấy từ tên gốc
    const d = mFold(kind, list);
    if (first) M.loadAt[kind] = 0; // có thể là bản cũ ⇒ lần gọi kế hỏi server luôn, không đợi 30s
    M.etag[kind] = et; // ghi sau khi giải mã xong: lỗi giữa chừng ⇒ lần sau tải lại
    return d;
  }).catch((e) => { M.loading[kind] = null; if (M.data[kind]) return M.data[kind]; throw e; }));
}

// /media/list?f=2 (media_proxy._columns, 2026-12-22): { cols, words, wcols, rows } ⇒ mảng mục như cũ. Cột tag / tác giả
// là số thứ tự trong words ⇒ đổi lại thành chữ (mọi mục dùng chung 1 bản chữ). Server cũ trả thẳng mảng ⇒ dùng luôn
function mUncol(o) {
  if (Array.isArray(o)) { for (const v of o) v.tags = capTags(v.tags); return o; }
  const { cols, words, rows } = o, isW = cols.map((c) => o.wcols.includes(c)), out = new Array(rows.length);
  const tagJ = cols.indexOf('tags'), capW = words.map(capName); // viết hoa 1 lần / chữ, mọi mục dùng chung
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i], v = {};
    for (let j = 0; j < r.length; j++) {
      const x = r[j];
      if (x === null) continue;
      v[cols[j]] = isW[j] && Array.isArray(x) ? (j === tagJ ? [...new Set(x.map((n) => capW[n]))] : x.map((n) => words[n])) : x;
    }
    out[i] = v;
  }
  return out;
}

// Thư mục + cây thư mục. Thư mục tự tạo / bộ đã chuyển (anh Thai 2026-12-08) lưu trong hist ⇒ đồng bộ Gist, tool tải
// ghi lại jsonl không đè: "mf:<id>" = { f: thư mục mới } (xoá ⇒ về thư mục gốc), "mdir:<kind>:<đường dẫn>" = thư mục tự tạo
const M_TAG_DIR = new Set(['inwporn']); // nguồn có tag = tên diễn viên = tên thư mục ⇒ video chung hiện ở thư mục mọi người (anh Thai 2026-12-30)
function mFold(kind, list) {
  const dirOf = new Map(); // tag đã viết hoa (capTags) ⇒ so tên thư mục không phân biệt hoa thường
  for (const v of list) if (M_TAG_DIR.has(v.src) && v.folder) dirOf.set(v.src + '/' + v.folder.toLowerCase(), v.f0);
  for (const v of list) {
    const o = histGet('mf:' + v.id);
    // chỉ chuyển trong cùng nguồn; chưa chuyển tay + thuộc bộ nhiều phần (mCnSeries) ⇒ thư mục con tên bộ
    v.f = o && o.f && o.f.split('/')[0] === v.f0.split('/')[0] ? mDirFix(o.f) : v._sg ? v.f0 + '/' + v._sg : v.f0;
    if (M_TAG_DIR.has(v.src)) {
      const fx = [...new Set((v.tags || []).map((t) => dirOf.get(v.src + '/' + t.toLowerCase())))].filter((p) => p && p !== v.f0 && p !== v.f);
      v.fx = fx.length ? fx : undefined;
    }
  }
  const tree = new Map([['', { count: 0, children: new Set(), cover: null }]]);
  const add = (f, v) => {
    let cur = '';
    if (v) tree.get('').count++;
    for (const seg of f.split('/')) {
      const next = cur ? cur + '/' + seg : seg;
      if (!tree.has(next)) tree.set(next, { count: 0, children: new Set(), cover: null });
      tree.get(cur).children.add(next);
      const n = tree.get(next);
      if (v) { n.count++; n.cover ??= v; }
      cur = next;
    }
  };
  // Ẩn khỏi danh sách (anh Thai 2026-12-18, "mh:<id>" / "mh:drama:<bộ>" trong hist ⇒ đồng bộ): bỏ khỏi all + cây thư mục
  // (danh sách, gợi ý, tìm kiếm đều đọc all), byId vẫn đủ ⇒ mở thẳng link vẫn xem được; trang ⋯ > Mục đã ẩn đọc .hidden
  const vis = [], hidden = [], dups = [], dedup = mDedupOn(kind);
  for (const v of list) (mHidOn(v) ? hidden : dedup && v.dupOf ? dups : vis).push(v);
  for (const v of vis) {
    add(v.f, v);
    for (const p of v.fx || []) { add(p); const n = tree.get(p); n.count++; n.cover ??= v; } // thư mục cha đã đếm ở v.f ⇒ không đếm lặp
  }
  const pre = 'mdir:' + kind + ':';
  for (const [k, h] of Object.entries(hist)) if (k.startsWith(pre) && !h.del && tree.has(k.slice(pre.length).split('/')[0])) add(mDirFix(k.slice(pre.length)));
  const eps = new Map();
  for (const v of list) { const k = mDramaKey(v); if (k) (eps.get(k) || eps.set(k, []).get(k)).push(v); }
  for (const a of eps.values()) a.sort((x, y) => (x.ep || 0) - (y.ep || 0));
  M.data[kind] = { all: vis, raw: list, hidden, dups, byId: new Map(list.map((v) => [v.id, v])), tree, eps };
  mFavMoveEps(M.data[kind].byId);
  return M.data[kind];
}
// E-hentai: cùng 1 truyện thường có nhiều bộ (bản dịch Anh / Trung / Hàn…, bản tải lại, bản Digital) ⇒ chỉ hiện 1 bộ,
// ưu tiên tiếng Anh (anh Thai 2026-12-20). Cùng truyện = cùng tác giả ([..] đầu tên) + trùng 1 trong các tên (tên gốc
// tách theo "|", bỏ mọi [..] (..) {..}, bỏ dấu). Bộ bị gộp: v.dupOf = id bộ được giữ; vẫn mở thẳng / lịch sử được.
// Tắt / bật bằng ô "Gộp bản trùng" trên danh sách bộ ảnh (mv-dedup-img, mặc định bật).
const M_LANGS = [['en', /english|英訳|英語|(?:^|[/,、\s])en(?:$|[/,、\s])/i], ['vi', /vietnam|tiếng việt/i], ['zh', /chinese|中国|中國|汉化|漢化|中文|翻译/i],
  ['ko', /korean|韓国|한국/i], ['es', /spanish|español/i], ['pt', /portug/i], ['ru', /russian/i], ['fr', /french/i], ['th', /thai/i],
  ['it', /italian/i], ['de', /german/i], ['id', /indonesia/i], ['uk', /ukrain/i], ['pl', /polish/i]];
const M_LANG_RANK = { en: 0, vi: 1, ja: 2, zh: 3 }; // không ghi ngôn ngữ ⇒ bản gốc (ja); ngôn ngữ khác xếp sau
// v.lang (tool tải ghi từ tag language: của e-hentai, 2026-12-20) chính xác hơn đoán theo tên ⇒ dùng trước
const M_LANG_NAME = { english: 'en', vietnamese: 'vi', japanese: 'ja', chinese: 'zh', korean: 'ko', spanish: 'es', portuguese: 'pt',
  russian: 'ru', french: 'fr', thai: 'th', italian: 'it', german: 'de', indonesian: 'id', ukrainian: 'uk', polish: 'pl' };
function mLangOf(o, lang) {
  if (lang) return M_LANG_NAME[lang] || lang;
  for (const [, g] of o.matchAll(/[[(]([^\])]*)[\])]/g)) for (const [k, re] of M_LANGS) if (re.test(g)) return k;
  return 'ja';
}
const mDedupOn = (kind) => (kind === 'img' || kind === 'video') && lsGet('mv-dedup-' + kind) !== '0';
// Video JAV (javcc, anh Thai 2026-12-24): cùng mã phim nhiều bản (SOE-503-RM / SOE-503 / SOE-503-SUB) ⇒ chỉ hiện 1 bản,
// ưu tiên RM (giảm khảm) ⇒ bản thường ⇒ SUB (phụ đề Anh cứng — phụ đề Việt làm từ subtitlecat theo mã nên bản nào cũng có).
// Mã + hậu tố lấy từ chữ đầu của tên (= đuôi link trang javcc.me/soe-503-rm). Cùng hạng ⇒ bản thêm sau cùng. Tắt bằng ô "Gộp bản trùng".
// javhdnow (2026-12-26): nguồn riêng ⇒ chỉ gộp trùng trong cùng nguồn, không ẩn phim của nguồn kia.
const M_JAV_SRC = new Set(['javcc', 'javhdnow']);
function mJavDup(list) {
  // đuôi link: soe-503 / soe-503-rm / -sub / -us / -un (đếm 2026-12-24: 5455 / 3686 / 1205 / 69 / 4); mã lạ (t28-498, start-285v)
  // ⇒ bỏ hậu tố đã biết, phần còn lại là mã. us / un (chưa rõ nghĩa) xếp sau bản thường, trước SUB
  const rank = { rm: 0, '': 1, us: 1.5, un: 1.5, sub: 2 };
  const groups = new Map();
  for (const v of list) {
    if (!M_JAV_SRC.has(v.src)) continue;
    delete v.dupOf;
    // danh sách /media/list bỏ page (_slim, chỉ còn cờ pg) ⇒ lấy chữ đầu của tên ("SOE-597-RM [Giảm…" / "SOE-597 Đừng…")
    const slug = (v.page ? String(v.page).replace(/\/+$/, '').split('/').pop() : String(v.title || '').trim().split(/[\s[(【]/)[0]).toLowerCase();
    const m = /^(.+?)(?:-(rm|sub|us|un))?$/.exec(slug);
    if (!m || !/\d/.test(m[1])) continue;
    const k = v.src + ':' + m[1].replace(/-/g, '');   // trang ghi lẫn có / không gạch (soe503 / soe-503, t-38002 / t38-002)
    (groups.get(k) || groups.set(k, []).get(k)).push({ v, r: rank[m[2] || ''] });
  }
  for (const g of groups.values()) {
    if (g.length < 2) continue;
    g.sort((a, b) => a.r - b.r || (b.v.at || 0) - (a.v.at || 0));
    for (const x of g.slice(1)) x.v.dupOf = g[0].v.id;
  }
}
function mDupMark(list) {
  // bỏ [..] {..} (ngôn ngữ, nhóm dịch, Digital…) và (..) không có số (tên parody / sự kiện); (..) có số giữ lại:
  // ngày đăng, số trang, số tập phân biệt các bộ khác nhau của cùng tác giả
  const nk = (s) => s.toLowerCase().replace(/[[{][^\]}]*[\]}]/g, ' ').replace(/\([^)\d]*\)/g, ' ').replace(/[^\p{L}\p{N}]+/gu, '');
  const longOk = (k) => k.length >= 8 || (k.length >= 4 && /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(k));
  const par = new Map(), find = (x) => { while (par.get(x) !== x) { par.set(x, par.get(par.get(x))); x = par.get(x); } return x; };
  const seen = new Map(), items = [];
  for (const v of list) {
    delete v.dupOf;
    // thư mục China ⇒ mCnDup lo: ở đây bỏ (..) không có chữ số ⇒ （第一集）/（第三集）, （前篇）/（后篇） thành trùng (ẩn nhầm chương)
    if (v.src !== 'ehentai' || !v.orig || mCnIn(v)) continue;
    const o = v.orig.normalize('NFKC');
    v._lg = mLangOf(o, v.lang);
    const m = /^\s*(?:\([^)]*\)\s*)?\[([^\]]+)\]/.exec(o), who = m ? nk(m[1].replace(/\(.*?\)/g, '')) : '';
    par.set(v.id, v.id); items.push(v);
    // "tên gốc | tên dịch" (đúng 2 phần) ⇒ 2 bí danh; nhiều "|" hơn là tên ghép (Nush | my mother | part 5) ⇒ giữ nguyên.
    // Số chương (Ch. 5 / Chapter 5 / Ep 5 / 第5話) ghép vào khoá: chương lẻ bản dịch có tên gốc trùng bản trọn bộ.
    const parts = o.split('|'), ch = (/(?:\bch(?:apter)?|\bep(?:isode)?|\bpart|\bvol|第)\.?\s*(\d+)/i.exec(o) || [])[1] || '';
    for (const alt of parts.length === 2 ? parts : [o]) {
      const k = nk(alt);
      if (!longOk(k)) continue;
      const key = who + '\n' + k + '#' + +ch, had = seen.get(key);
      if (!had) { seen.set(key, v); continue; }
      // số trang chênh > 1,5 lần ⇒ không phải cùng 1 bộ (chương lẻ vs trọn bộ, bản cắt vs bản đủ)
      const a = v.count || 0, b = had.count || 0;
      if (a && b && Math.max(a, b) > 1.5 * Math.min(a, b)) continue;
      par.set(find(v.id), find(had.id));
    }
  }
  const groups = new Map();
  for (const v of items) { const r = find(v.id); (groups.get(r) || groups.set(r, []).get(r)).push(v); }
  // bản cũ đã có bản mới hơn (v.newer = id bản mới, tool tải ghi) ⇒ không giữ bản cũ khi chọn đại diện nhóm
  const byId = new Map(items.map((v) => [v.id, v]));
  const rank = (v) => (v.newer && byId.has(v.newer) ? 9 : M_LANG_RANK[v._lg] ?? 4);
  for (const g of groups.values()) {
    if (g.length < 2) continue;
    g.sort((a, b) => rank(a) - rank(b) || (b.count || 0) - (a.count || 0) || (b.at || 0) - (a.at || 0));
    for (const v of g.slice(1)) v.dupOf = g[0].id;
  }
  // bản mới hơn nằm khác nhóm (đổi hẳn tên) ⇒ bản cũ vẫn ẩn theo bản mới
  for (const v of items) if (!v.dupOf && v.newer && byId.has(v.newer)) v.dupOf = v.newer;
}
// E-Hentai: _China / China / China_2 / China_3 (tải nhiều đợt, 1 bộ nằm 2–3 chỗ) ⇒ 1 thư mục China_Mother (anh Thai 2027-01-02).
// China_Milf = thư mục riêng (link tìm milf, 2027-01-01); ẩn bản trùng + gom bộ nhiều phần chạy riêng từng thư mục
// Đổi lúc đọc danh sách, không sửa jsonl (máy A10 đang ghi cùng file). Bộ đã "Chuyển vào thư mục" cũ ⇒ mDirFix đổi theo
const M_DIR_ALIAS = { ehentai: { _China: 'China_Mother', China: 'China_Mother', China_2: 'China_Mother', China_3: 'China_Mother' } };
const M_CN_DIRS = ['E-Hentai/China_Mother', 'E-Hentai/China_Milf'];
function mDirFix(f) {
  const s = f.split('/'), src = Object.keys(SRC_NAME).find((k) => SRC_NAME[k] === s[0]), to = M_DIR_ALIAS[src]?.[s[1]];
  if (to) s[1] = to;
  return s.join('/');
}
// Truyện Trung (thư mục China): tên tự đặt, không theo mẫu e-hentai ⇒ mDupMark bắt sót. Ghi chú bản dịch / bản đẹp / đã xong
// không làm khác bộ ⇒ bỏ khi so
const M_CN_JUNK = /中国語|中國語|中文(?:汉化|翻译|版)?|汉化|漢化|简体|繁體|chinese|\bchn\b|\bcn\b|\bch\b|english|\beng\b|\bmtl\b|ai\s*translated|machine translation|完结篇?|完結|大结局|完整版|无水印?|無水印|无码|無修正|无修|高清|原版|付费版|定制版|合集版|自用版|重制版|\bhd\b|png格式版|見本|预览|連載中|连载中|ongoing|\(完\)|（完）|完$/gi;
const M_CN_BRK = /[[【［〔(（{《][^\]】］〕)）}》]*[\]】］〕)）}》]|^\s*☆[^☆]+☆/g;
const M_CN_NUM = '〇零一二三四五六七八九十百两';
const mCnIn = (v) => v.src === 'ehentai' && M_CN_DIRS.includes(v.f0);
const mCnTitle = (v) => (v.orig || v.title || '').normalize('NFKC');
const mCnHan = (k) => /[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}]/u.test(k);
const mCnLong = (k, n) => (mCnHan(k) ? k.length >= n : k.length >= n * 2);   // n chữ Hán ≈ 2n chữ cái La-tinh
const mCnJunk = (s) => s.replace(M_CN_JUNK, ' ');
// tác giả = ngoặc đầu tên ([19] / 【guanzhu】 / ［春天！］); "[3D]" là nhãn, không phải tác giả
function mCnAuthor(o) {
  const a = ((/^\s*[[【［☆]([^\]】］☆]+)[\]】］☆]/.exec(o) || [])[1] || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
  return a === '3d' || a === 'pixiv' ? '' : a;
}
// Bản trùng: khoá (bỏ tác giả + ghi chú) chứa nhau + số trang chênh ≤ max(2, 1%) ⇒ giữ bản nhiều trang hơn / mới hơn
// (thử trên 495 bộ: "1-9（原版无水印）" 911 trang = "1-9（完结）" 912, "我和儿子的秘密" 1582 = "我和儿子的秘密1-4" 1583)
function mCnDup(list) {
  const key = (o) => mCnJunk(o.replace(/^\s*[[【［][^\]】］]+[\]】］]/, ' ').replace(M_CN_BRK, (g) => (g.search(M_CN_JUNK) >= 0 ? ' ' : g)))
    .replace(/(\d+)\s*[-～~]\s*(\d+)/g, (m, a, b) => +a + '-' + +b).replace(/\b0+(\d)/g, '$1').toLowerCase().replace(/[^\p{L}\p{N}-]+/gu, '');
  const items = list.filter((v) => mCnIn(v) && !v.dupOf && v.count).map((v) => ({ v, k: key(mCnTitle(v)) })).filter((x) => mCnLong(x.k, 2));
  items.sort((a, b) => b.v.count - a.v.count || (b.v.at || 0) - (a.v.at || 0));
  for (let i = 0; i < items.length; i++) {
    const a = items[i];
    if (a.v.dupOf) continue;
    for (let j = i + 1; j < items.length; j++) {
      const b = items[j];
      const d = a.v.count - b.v.count;
      if (d > Math.max(2, 0.03 * a.v.count)) break;   // xếp theo số trang giảm dần ⇒ xa hơn là hết
      // tên + số tập y hệt ("退魔巫女 5" 200 trang = "退魔巫女 05" 203) ⇒ cho chênh tới 3%
      if (!b.v.dupOf && (a.k === b.k || (d <= Math.max(2, 0.01 * a.v.count) && (a.k.includes(b.k) || b.k.includes(a.k))))) b.v.dupOf = a.v.id;
    }
  }
}
// Bộ nhiều phần ⇒ v._sg = tên thư mục con (mFold đặt vào China/<tên>). Khoá bộ = tên bỏ ngoặc, số tập / chương / phần,
// chữ ghi chú, cắt phụ đề sau "-" ":" "|". Cùng khoá (≥ 3 chữ Hán; 2 chữ thì phải cùng tác giả) hoặc khoá này là phần đầu
// khoá kia (≥ 4 chữ, tác giả không khác nhau: 美母の堕 + 美母の堕 11 福利, 魔堕之欲 + 魔堕之欲后传) ⇒ 1 bộ. Bộ ≥ 2 truyện
// (không tính bản trùng) mới tạo thư mục con
function mCnSeries(list) {
  const items = [], short = [];
  for (const v of list) {
    delete v._sg;
    if (!mCnIn(v)) continue;
    const o = mCnTitle(v), au = mCnAuthor(o);
    let s = o.replace(M_CN_BRK, ' ').replace(/^\s*\d+p\s*[-–—]+/i, ' ').replace(/[·・]\s*[续續]\s*$/, ' ')   // "948p--tên", "tên·续"
      .replace(new RegExp(`第\\s*[\\d${M_CN_NUM}]+\\s*[-～~]?\\s*[\\d${M_CN_NUM}]*\\s*[章话話集部季篇卷回]`, 'g'), ' ')
      .replace(/\b(?:chapter|chap|ch|ep|episode|part|pt|vol|season)\s*\.?\s*\d+(?:\s*[-+&~]\s*\d+)?/gi, ' ')
      .replace(/\b(?:first|second|third|final)\s+chapter\b/gi, ' ')
      .replace(/\d+\s*(?:[-～~+＋到/])\s*\d+/g, ' ').replace(/\d+/g, ' ')
      .replace(/(?:上|中|下|前|后|後|番外|正|特别|特別)篇|番外|序章|终章|福利|短篇|写真/g, ' ');
    s = mCnJunk(s);
    const cut = s.split(/\s[-–—|]\s|[：:|—–_]|-(?=\S)/)[0], kc = cut.toLowerCase().replace(/[^\p{L}]+/gu, '');
    const [k, show] = mCnLong(kc, 3) ? [kc, cut] : [s.toLowerCase().replace(/[^\p{L}]+/gu, ''), s];
    const g = mCnLong(k, 3) ? k : mCnLong(k, 2) && au ? au + '|' + k : '';
    if (g || mCnLong(k, 2)) (g ? items : short).push({ v, g, k, au, show: show.replace(/\s+/g, ' ').replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}!?！？]+$/gu, '') });
  }
  const groups = new Map();
  for (const x of items) (groups.get(x.g) || groups.set(x.g, []).get(x.g)).push(x);
  // tên 2 chữ không ghi tác giả ("蜜母") ⇒ vào bộ cùng tên có tác giả ("[瓍瑭] 蜜母 01-09") nếu chỉ có đúng 1 bộ như vậy
  for (const x of short) {
    const to = [...groups.keys()].filter((k) => k.endsWith('|' + x.k) && k !== '|' + x.k);
    const g = to.length === 1 ? to[0] : '|' + x.k;
    (groups.get(g) || groups.set(g, []).get(g)).push(x);
  }
  const keys = [...groups.keys()].filter((k) => !k.includes('|')).sort((a, b) => a.length - b.length);
  const aus = (g) => new Set(g.map((x) => x.au).filter(Boolean));
  for (const a of keys) {
    if (!groups.has(a) || !mCnLong(a, 4)) continue;
    for (const b of keys) {
      if (a === b || !groups.has(b) || !b.startsWith(a)) continue;
      const A = aus(groups.get(a)), B = aus(groups.get(b));
      if (A.size && B.size && ![...A].some((x) => B.has(x))) continue;
      groups.get(a).push(...groups.get(b));
      groups.delete(b);
    }
  }
  for (const g of groups.values()) {
    if (g.filter((x) => !x.v.dupOf).length < 2) continue;
    let name = g.reduce((m, x) => (x.k.length < m.k.length ? x : m)).show.replace(/\//g, '／');
    // tên Anh + Trung ("Mom's Yoga 妈妈的瑜伽") ⇒ chỉ giữ phần chữ Trung: tên thư mục luôn dịch sang tiếng Việt (MTT_DIR_SEL),
    // dịch cả 2 phần ra nghĩa lặp đôi ("Yoga của mẹ Yoga của mẹ")
    const han = name.match(/[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}][\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}\p{N}\s·,，!?！？]*/gu);
    if (han && /[A-Za-z'’]{2,}[\s.]+[A-Za-z'’]{2,}/.test(name) && han.join('').length >= 3) name = han.join(' ').trim();
    for (const x of g) x.v._sg = name;
  }
}
const mRefold = () => { for (const k of Object.keys(M.data)) if (M.data[k]) mFold(k, M.data[k].raw); };

// Hộp "Chuyển vào thư mục": bấm thư mục cùng nguồn ⇒ chuyển; tạo thư mục mới trong thư mục đang mở (cùng nguồn) rồi chuyển
function mMoveModal(kind, v) {
  const root = v.f0.split('/')[0], tree = M.data[kind].tree;
  const home = v._sg ? v.f0 + '/' + v._sg : v.f0;   // truyện thuộc bộ nhiều phần (mCnSeries) ⇒ chỗ ban đầu là thư mục con của bộ
  const cur = new URLSearchParams(location.hash.split('?')[1] || '').get('f') || '';
  const here = cur === root || cur.startsWith(root + '/') ? cur : root;
  const dirs = [...tree.keys()].filter((p) => p === root || p.startsWith(root + '/')).sort((a, b) => M_COLL.compare(a, b));
  const mine = (p) => { const h = histGet('mdir:' + kind + ':' + p); return h && !tree.get(p).count; }; // tự tạo + đang trống ⇒ xoá được
  let m = $('mMoveModal');
  if (!m) {
    m = document.createElement('div');
    m.className = 'modal'; m.id = 'mMoveModal';
    document.body.appendChild(m);
  }
  const row = (p) => `<div class="mv-dir${p === v.f ? ' on' : ''}" data-p="${esc(p)}" style="padding-left:${10 + (p.split('/').length - 1) * 16}px">
      ${icon('folder', 'sm')}<span class="dup-t">${esc(p === root ? root + ' (gốc)' : mLast(p))}</span>
      ${p === v.f ? '<span class="dup-s">đang ở đây</span>' : ''}${mine(p) ? `<button class="ab-btn" data-rmdir="${esc(p)}" title="Xoá thư mục trống">${icon('x', 'sm')}</button>` : ''}</div>`;
  m.innerHTML = `<div class="modal-box dup-box">
    <div class="modal-head">${icon('folder')} Chuyển vào thư mục<button class="ab-btn" data-close title="Đóng">${icon('x')}</button></div>
    <p class="dup-sub">${esc(v.title)}</p>
    <div class="dup-list">${dirs.map(row).join('')}</div>
    <form class="mv-new" id="mMoveNew"><input placeholder="Thư mục mới trong “${esc(mLast(here))}”" maxlength="80"><button class="icon-btn primary" type="submit">Tạo + chuyển</button></form>
    ${v.f !== home ? `<div class="modal-foot"><button class="icon-btn" data-reset>Về thư mục ban đầu (${esc(mLast(home))})</button></div>` : ''}
  </div>`;
  m.hidden = false;
  const done = (f) => {
    if (f === home) histDel(['mf:' + v.id]); else histSet('mf:' + v.id, { f });
    m.hidden = true;
    mRefold(); mRoute();
    showToast('Đã chuyển vào ' + mLast(f), 'success');
  };
  m.onclick = (e) => {
    if (e.target === m || e.target.closest('[data-close]')) { m.hidden = true; return; }
    const rd = e.target.closest('[data-rmdir]');
    if (rd) { histDel(['mdir:' + kind + ':' + rd.dataset.rmdir]); mRefold(); mMoveModal(kind, v); mRoute(); return; }
    if (e.target.closest('[data-reset]')) return done(home);
    const d = e.target.closest('.mv-dir');
    if (d && d.dataset.p !== v.f) done(d.dataset.p);
  };
  $('mMoveNew').onsubmit = (e) => {
    e.preventDefault();
    const name = e.target.querySelector('input').value.replace(/[\/]+/g, ' ').trim();
    if (!name) return;
    const f = here + '/' + name;
    histSet('mdir:' + kind + ':' + f, { on: 1 });
    done(f);
  };
  setTimeout(() => m.querySelector('input').focus(), 50);
}

// =====================================================================
// Ảnh bìa: hàng đợi ưu tiên ảnh đang hiện (8 ảnh / lần — server thu nhỏ + lưu đĩa, sw.js lưu tiếp trên máy)
// =====================================================================
const mThumbWait = new Set(), mThumbActive = new Set();
const mThumbObs = new IntersectionObserver((es) => { for (const e of es) e.target._near = e.isIntersecting; mPump(); }, { rootMargin: '400px 0px' });
function mWatchThumbs(root) {
  for (const img of mThumbActive) if (!img.isConnected) { img.removeAttribute('src'); mThumbActive.delete(img); }
  for (const img of mThumbWait) if (!img.isConnected) { mThumbObs.unobserve(img); mThumbWait.delete(img); }
  root.querySelectorAll('img[data-thumb]').forEach((img) => {
    const u = img.dataset.thumb;
    if (!u) return;
    // ảnh đã tải được ⇒ gán thẳng (trình duyệt còn giữ trong bộ nhớ) — vẽ lại danh sách không còn nháy trắng rồi hiện lại
    if (mThumbOk.has(u)) { img.onload = () => mPortrait(img); img.crossOrigin = 'anonymous'; img.src = u; return; }
    mThumbWait.add(img); mThumbObs.observe(img);
  });
}
const mThumbOk = new Set();
let mThumbSrv = false; // server đã trả được 1 ảnh /media/thumb ⇒ không phải server cũ
function mPump() {
  while (mThumbActive.size < 8) {
    let best = null, bestScore = Infinity;
    for (const img of mThumbWait) {
      if (!img._near) continue;
      const r = img.getBoundingClientRect();
      const score = r.bottom > 0 && r.top < innerHeight ? r.top + r.left / 1e4 : 1e5 + (r.top < 0 ? -r.bottom : r.top - innerHeight);
      if (score < bestScore) { bestScore = score; best = img; }
    }
    if (!best) return;
    mThumbWait.delete(best); mThumbObs.unobserve(best); mThumbActive.add(best);
    const img = best;
    const done = (ok) => {
      mThumbActive.delete(img);
      if (ok) { mPortrait(img); if (!img._fb) { mThumbOk.add(img.dataset.thumb); if (img.src.includes('/media/thumb?')) mThumbSrv = true; } if (mThumbOk.size > 1500) mThumbOk.delete(mThumbOk.values().next().value); }
      else if (!img._fb && !mThumbSrv && img.src.includes('/media/thumb?') && !/\.(mp4|webm|m3u8)|video\.twimg/i.test(decodeURIComponent(img.src))) {
        // server cũ (chưa có ảnh thu nhỏ) ⇒ thử ảnh gốc qua /m như trước, 1 lần. Server đã trả được ảnh thu nhỏ (mThumbSrv) ⇒
        // thu nhỏ hỏng là do nguồn ⇒ /m cũng hỏng, thử nữa chỉ giữ chỗ tải thêm ~10s (2026-12-12)
        img._fb = true; mThumbActive.add(img); img.src = img.src.replace('/media/thumb?', '/m?'); return;
      } else if (img.dataset.alt) {
        // ảnh bìa lỗi mà có ảnh dự phòng (thẻ người mẫu: bìa các bộ khác) ⇒ thử ảnh kế
        const alt = img.dataset.alt.split('\n');
        img.dataset.thumb = alt.shift(); img.dataset.alt = alt.join('\n'); img._fb = false;
        mThumbWait.add(img);
      } else img.style.opacity = 0;
      mPump();
    };
    img.onload = () => done(true);
    img.onerror = () => done(false);
    img.crossOrigin = 'anonymous'; // request CORS ⇒ sw.js lưu được ảnh bìa (ảnh opaque không lưu)
    img.src = img.dataset.thumb;
  }
}
let mScrollT;
addEventListener('scroll', () => { clearTimeout(mScrollT); mScrollT = setTimeout(mPump, 120); }, { passive: true });
// Ảnh dọc trong khung ngang (poster) ⇒ hiện trọn ảnh, 2 bên nền mờ của chính ảnh (Local Cinema)
function mPortrait(img) {
  const box = img.closest('.thumb, .fimg');
  if (!box || box.closest('.mcard[data-album]')) return;
  if (img.naturalHeight <= img.naturalWidth * 1.05) return;
  box.classList.add('portrait');
  box.style.setProperty('--bgimg', `url("${img.src}")`);
}

// =====================================================================
// HTML dùng chung
// =====================================================================
// Tên phim JavCC LUÔN dịch sang tiếng Việt, kể cả khi tắt nút dịch tiêu đề (anh Thai 2026-12-25) ⇒ mTtScan tìm [data-vi]
const mVi = (v) => (M_JAV_SRC.has(v.src) ? ' data-vi="1"' : '');
// Ngày của phim: yr=1 (javhdnow, 2026-12-26) ⇒ trang nguồn chỉ ghi năm ⇒ hiện năm, không có năm ⇒ để trống (đừng hiện ngày lấy link)
const mFilmDay = (v) => (v.yr ? String(v.year || '') : mDate(v.upd || v.at));
function mCardHtml(v, showFolder, extraSub = '') {
  const h = mH(v.id), pct = mPct(h) * 100;
  const tNew = v.drama || M_JAV_SRC.has(v.src) ? v.upd || v.at : v.at; // phim nhiều tập (thẻ bộ + thẻ tập ở lịch sử…) + phim JAV: theo ngày ra, không theo ngày lấy link
  const isNewV = tNew && Date.now() / 1000 - tNew < 7 * 86400;
  return `<a class="mcard" href="#/video/watch/${v.id}" data-id="${v.id}">
    <div class="thumb">
      <img data-thumb="${esc(mThumb(v))}" alt="">${v.thumb ? '' : icon('film')}
      ${mFavBtn(mFavId(v))}
      ${isNewV ? '<span class="badge left">MỚI</span>' : ''}
      ${v._eps ? `<span class="badge">${v._eps.length} tập</span>` : v.dur ? `<span class="badge">${mDur(v.dur)}</span>` : ''}
      ${pct ? `<span class="progress" style="width:${pct}%"></span>` : ''}
    </div>
    <div class="title"${mVi(v)}>${esc(v.title)}</div>
    <div class="sub">${extraSub || (v._eps && h && !h.del ? `${icon('play', 'fill sm')} Đang xem tập ${v.ep}/${v._eps.length}` : `${showFolder ? icon('folder', 'sm') + ' ' + esc(mLast(v.f)) + ' · ' : ''}${v._eps ? v._eps.length + ' tập · ' : ''}${mFilmDay(v)}`)}</div>
  </a>`;
}
function mAlbumCardHtml(b, showFolder, extraSub = '') {
  const h = mH(b.id), pct = mPct(h) * 100;
  // Truyện chia chương (vinahentai, b.chapN) ⇒ "12 chap · Đang tiến hành" như Local Cinema
  const n = b.vids ? `${b.count - b.vids} ảnh · ${b.vids} video` : b.chapN ? `${b.chapN} chap${b.status ? ' · ' + esc(b.status) : ''}` : `${b.count || 0} ảnh`;
  const sub = extraSub || (mDone(h) ? `${icon('check', 'sm')} Đã đọc xong · ${n}` : h && h.pos ? `Đang đọc trang ${h.pos + 1}/${b.count}` : `${showFolder ? esc(mLast(b.f)) + ' · ' : ''}${n}`);
  // Bộ có video (twitter) ⇒ mở thẳng màn lướt video kiểu TikTok (reels.js); nút ảnh trên thanh sang xem ảnh
  // e-hentai, vinahentai: tên bộ dài ⇒ 3 dòng thay vì 2 (anh Thai 2026-12-20, .mcard.t3 trong media.css)
  return `<a class="mcard${b.src === 'ehentai' || b.src === 'vinahentai' ? ' t3' : ''}" data-album="1" href="${mAlbumHref(b)}" data-id="${b.id}">
    <div class="thumb">
      <img data-thumb="${esc(mPT(b.src, b.cover))}" alt="">
      ${mFavBtn(b.id)}
      ${b.at && Date.now() / 1000 - b.at < 7 * 86400 ? `<span class="badge left${b.lastChap ? ' top' : ''}">MỚI</span>` : ''}
      ${b.lastChap ? `<span class="badge chap" data-chap="#/img/view/${b.id}?c=${b.chapN}">${esc(b.lastChap)}</span>` : ''}
      <span class="badge">${b.count || 0}</span>
      ${pct ? `<span class="progress" style="width:${pct}%"></span>` : ''}
    </div>
    <div class="title">${esc(b.title)}</div>
    <div class="sub">${sub}</div>
  </a>`;
}
// Bấm thẻ bộ ảnh: twitter có video ⇒ lướt video; truyện chia chương ⇒ trang chi tiết chọn chương (Local Cinema);
// e-hentai ⇒ trang chi tiết kiểu gallery gốc (ireader.js irGallery, anh Thai 2026-12-20); còn lại ⇒ đọc
const mAlbumHref = (b) => `#/img/${b.vids ? 'reels' : b.chapN || b.src === 'ehentai' ? 'manga' : 'view'}/${b.id}`;
// Nhãn chương mới nhất trên ảnh bìa ⇒ vào thẳng chương đó (không lồng <a> trong <a> được nên bắt ở pha capture)
document.addEventListener('click', (e) => {
  const c = e.target.closest('.mv .mcard [data-chap]');
  if (!c) return;
  e.preventDefault(); e.stopPropagation();
  if (Date.now() - mLastScroll >= 350) location.hash = c.dataset.chap;
}, true);
const mItem = (kind, v, showFolder, sub) => (kind === 'img' ? mAlbumCardHtml(v, showFolder, sub) : mCardHtml(v, showFolder, sub));
function mFolderCardHtml(kind, p) {
  const n = M.data[kind].tree.get(p), cov = n.cover;
  const url = cov ? (kind === 'img' ? mPT(cov.src, cov.cover) : mThumb(cov)) : '';
  return `<a class="fcard" href="${esc(mFolderLink(kind, p))}">
    <div class="fimg">${icon('folder')}${url ? `<img data-thumb="${esc(url)}" alt="">` : ''}</div>
    <div style="min-width:0;flex:1"><div class="fname" title="${esc(mLast(p))}">${esc(mLast(p))}</div>
      <div class="fcount">${n.count} ${KINDS[kind].unit}${n.children.size ? ` · ${n.children.size} thư mục` : ''}</div></div>
  </a>`;
}
// BuonDua (anh Thai 2026-12-10: 42 thư mục con = 42 người mẫu ⇒ điện thoại cuộn ~3000px mới tới danh sách bộ) ⇒ KHÔNG hiện
// khối thẻ thư mục; danh sách hiện thẳng mọi bộ (dưới thẻ có tên người mẫu) + ô chọn "Người mẫu" trên thanh công cụ.
// Chỉ BuonDua (anh Thai chốt) — E-Hentai và thư mục khác vẫn hiện thẻ thư mục như cũ.
// JavCC (2026-12-24): như vậy với diễn viên (video).
const M_PICK = { BuonDua: 'Người mẫu', JavCC: 'Diễn viên', JavHDNow: 'Diễn viên' };
const mFoldersHtml = (kind, f, subs) => M_PICK[f] ? ''
  : `<h2 class="section-h">Thư mục (${subs.length})</h2><div class="folders">${subs.map((p) => mFolderCardHtml(kind, p)).join('')}</div>`;
// Nút "Người mẫu" (đầu hàng sắp xếp, anh Thai chọn chỗ này) ⇒ BuonDua?mode=model: lưới thẻ MỖI NGƯỜI MẪU 1 THẺ
// (ảnh bìa như thẻ bộ ảnh, tên + số bộ), bấm thẻ ⇒ vào thư mục người đó. Bấm lại nút ⇒ về danh sách bộ.
const mModelPar = (kind, f) => (M_PICK[f.split('/')[0]] && f.split('/').length <= 2 && M.data[kind].tree.has(f.split('/')[0]) ? f.split('/')[0] : null);
function mModelTabHtml(kind, f, on) {
  const par = mModelPar(kind, f);
  if (par == null) return '';
  const href = mFolderLink(kind, par) + (on ? '' : '&mode=model');
  const me = f !== par ? mFavBtn(mModelId(f), 'tab', ' Yêu thích') : ''; // đang xem 1 người mẫu ⇒ ♡ người này
  return `<a class="tab ${on ? 'active' : ''}" href="${esc(href)}">${icon('user', 'sm')} ${M_PICK[par]}</a>${me}`;
}
// Yêu thích người mẫu (anh Thai 2026-12-10): khoá hist "fav:m:mdl:<thư mục mã hoá>" (favToggle như yêu thích bộ ảnh ⇒
// đồng bộ mọi máy; byId không có "mdl:" nên không lẫn vào danh sách bộ yêu thích). Thẻ người mẫu có ♡, người yêu thích
// xếp đầu lưới; trang Yêu thích (#/img/fav) có hàng "Người mẫu yêu thích"; trong thư mục 1 người có nút ♡ Yêu thích.
const mModelId = (p) => 'mdl:' + encodeURIComponent(p);
const mModelFavs = (kind) => favList().filter((u) => u.startsWith('m:mdl:')).map((u) => decodeURIComponent(u.slice(6))).filter((p) => M.data[kind].tree.has(p));
function mModelCovers(kind, par) { // thư mục người mẫu ⇒ bìa vài bộ khác (bìa đầu lỗi thì thử lần lượt)
  const tree = M.data[kind].tree, alts = new Map();
  for (const v of M.data[kind].all) {
    if (!(v.cover || v.thumb) || !mIn(v, par) || v.f === par) continue;
    const p = par + '/' + v.f.slice(par.length + 1).split('/')[0], a = alts.get(p) || alts.set(p, []).get(p);
    if (a.length < 4 && v !== tree.get(p)?.cover) a.push(mThumb(v));
  }
  return alts;
}
// Ảnh đại diện diễn viên JavCC (anh Thai 2026-12-24: thẻ diễn viên dùng avatar thay bìa phim; 2026-12-25: ảnh DMM 125px mờ ⇒ ảnh nét,
// cắt vuông quanh mặt, để sẵn trong icons/jav/<Tên_diễn_viên>.webp). Nguồn 2026-12-26: sexyfans.jp/actresses 640px (anh Thai chọn; tra tên Nhật + trùng mã phim);
// 4 người bên đó không có ảnh (Akiho Yoshizawa, Anri Okita, Moa Maeda, Suzu Mitake) ⇒ giữ ảnh gfriends. Hikari Hime: chưa rõ là ai ⇒ bìa phim.
// Diễn viên mới: thêm file ảnh + tên ở đây; thay ảnh cũ ⇒ tăng ?v= ở mAvatar.
const M_AVATAR = new Set(["Ai Hongo","Ai Sayama","Ai Uehara","Aika Yumeno","Aimi Yoshikawa","Akari Aramura","Aki Sasaki","Akiho Yoshizawa","Alice Kisaki","Ameri Ichinose","Amiri Saitou","An Mitsumi","Anri Okita","Aoi Ichino","Aoi Kururugi","Arisu Nanase","Asahi Mizuno","Asuna Kawai","Ayane Sezaki","Azu Amatsuki","Azusa Nagasawa","Eimi Fukada","Emi Nishino","Emily Yuuhina","Futaba Kurimiya","Hibiki Otsuki","Hikari Kisaki","Hime Hayasaka","Hinako Mori","Hizuki Rui","Honoka Ashina","Honoka Mihara","Honoka Yonekura","Ichika Matsumoto","Jun Aizawa","Jun Kakei","Jun Kasui","Kaho Yukishiro","Kana Momonogi","Karen Yuzuriha","Kirara Asuka","Konan Koyoi","Konomi Yoshinaga","Leona Kirishima","Mami Mashiro","Marks Melody","Maron Natsuki","Mayu Suzuki","Mayuki Itou","Meguri","Mei Itsukaichi","Mei Satsuki","Meisa Kawakita","Mia Kamiki","Michiru Sakura","Miku Ohashi","Mina Kitano","Minami Aizawa","Minami Sawakita","Mion Sonoda","Mirei Shinonome","Miru","Miru Sakamichi","Miu Shiromine","Miyu Otori","Moa Maeda","Moe Amatsuka","Moka Haruhi","Momo Sakura","Momoka Nishina","Monami Takarada","Nami Kuroki","Nao Jinguuji","Nao Satsuki","Nao Wakana","Nao Yuuri","Nene Tanaka","Niko Kawagoe","Non Ohana","Nozomi Ishihara","Rea Maruishi","Rei Kamiki","Reiko Kobayakawa","Remu Suzumori","Reona Tomiyasu","Riho Fujimori","Rikka Ono","Rin Hachimitsu","Rina Ishihara","Rio Nagarekawa","Riri Nanatsumori","Ryo Ayumi","Saeko Matsushita","Saika Kawakita","Sakura Kirishima","Sakura Miura","Sana Matsunaga","Sarina Momonaga","Sayuri Hayama","Shoko Takahashi","Shouko Akiyama","Shuri Yamamoto","Suzu Mitake","Suzume Mino","Touka Rinne","Tsubaki Sannomiya","Tsubasa Amami","Tsukasa Aoi","Tsumugi Akari","Ururu Jun","Yua Mikami","Yui Azusa","Yui Hatano","Yuika Onosaka","Yuka Murakami","Yuki Makimotochi","Yuma Sano","Yume Nikaidou","Yuuka Niizuma","Yuuko Ono"]);
const mAvatar = (p) => ([SRC_NAME.javcc, SRC_NAME.javhdnow].includes(p.split('/')[0]) && M_AVATAR.has(mLast(p)) ? `icons/jav/${mLast(p).replace(/ /g, '_')}.webp?v=2` : '');
function mModelCardHtml(kind, p, alts) {
  const n = M.data[kind].tree.get(p), cov = n.cover, av = mAvatar(p);
  // avatar lỗi (DMM đổi / mạng) ⇒ data-alt thử bìa phim như cũ
  const alt = [...(av && cov ? [mThumb(cov)] : []), ...(alts.get(p) || [])];
  return `<a class="mcard" ${kind === 'img' ? 'data-album="1" ' : ''}href="${esc(mFolderLink(kind, p))}">
      <div class="thumb${av ? ' avatar' : ''}">${av || cov ? `<img data-thumb="${esc(av || mThumb(cov))}" data-alt="${esc(alt.join('\n'))}" alt="">` : icon('user')}${mFavBtn(mModelId(p))}<span class="badge">${n.count}</span></div>
      <div class="title">${esc(mLast(p))}</div><div class="sub">${n.count} ${KINDS[kind].unit}</div></a>`;
}
function mModelGridHtml(kind, par, sort) {
  const tree = M.data[kind].tree, alts = mModelCovers(kind, par);
  const fav = (p) => (mFavOn(mModelId(p)) ? 0 : 1);
  const kids = [...tree.get(par).children].sort((a, b) => fav(a) - fav(b) || (sort === 'name' ? 0 : tree.get(b).count - tree.get(a).count) || M_COLL.compare(mLast(a), mLast(b)));
  return `<div class="mgrid${kind === 'img' ? ' album' : ''}">${kids.map((p) => mModelCardHtml(kind, p, alts)).join('')}</div>`;
}
function mCrumbs(kind, f, last) {
  const parts = f ? f.split('/') : [];
  let acc = '';
  const links = [`<a href="${KINDS[kind].base}">${icon(kind === 'img' ? 'image' : 'film', 'sm')} ${KINDS[kind].home}</a>`];
  parts.forEach((seg) => { acc = acc ? acc + '/' + seg : seg; links.push(`<a href="${esc(mFolderLink(kind, acc))}">${esc(mSeg(seg))}</a>`); });
  if (last) links.push(`<b>${last}</b>`);
  else if (links.length > 1) links[links.length - 1] = `<b>${esc(mSeg(parts[parts.length - 1]))}</b>`;
  return `<nav class="crumbs">${links.join(icon('right', 'sm sep'))}</nav>`;
}
function mPager(cur, pages, link) {
  if (pages <= 1) return '';
  const nums = [];
  for (let i = 1; i <= pages; i++) if (i === 1 || i === pages || Math.abs(i - cur) <= 2) nums.push(i); else if (nums[nums.length - 1] !== '…') nums.push('…');
  return `<div class="pager">
    <button ${cur === 1 ? 'disabled' : ''} data-go="${esc(link(cur - 1))}">${icon('left')}</button>
    ${nums.map((n) => (n === '…' ? '<button disabled>…</button>' : `<button class="${n === cur ? 'active' : ''}" data-go="${esc(link(n))}">${n}</button>`)).join('')}
    <button ${cur === pages ? 'disabled' : ''} data-go="${esc(link(cur + 1))}">${icon('right')}</button>
    ${nums.includes('…') ? `<form class="pager-jump" novalidate data-tpl="${esc(link('__P__'))}" data-max="${pages}">
      <input type="number" min="1" max="${pages}" placeholder="${cur}/${pages}" aria-label="Nhảy tới trang"><button type="submit" title="Nhảy tới trang">${icon('arrowRight')}</button>
    </form>` : ''}
  </div>`;
}
function mBindPager(root) {
  root.querySelectorAll('[data-go]').forEach((b) => (b.onclick = () => { location.hash = b.dataset.go; scrollTo(0, 0); }));
  root.querySelectorAll('.pager-jump').forEach((f) => (f.onsubmit = (e) => {
    e.preventDefault();
    const n = Math.round(+f.querySelector('input').value);
    if (!n) return;
    location.hash = f.dataset.tpl.replace('__P__', Math.min(+f.dataset.max, Math.max(1, n)));
    scrollTo(0, 0);
  }));
}
// Số mục / trang = bội số số cột lưới ⇒ hàng cuối luôn đầy (Local Cinema fitPerPage)
function mFitPer(kind, root) {
  const g = document.createElement('div');
  g.className = 'mgrid' + (kind === 'img' ? ' album' : '');
  g.style.cssText = 'visibility:hidden;height:0;overflow:hidden';
  root.appendChild(g);
  const n = getComputedStyle(g).gridTemplateColumns.split(' ').filter(Boolean).length || 1;
  g.remove();
  return Math.max(n, Math.round(M_PER[kind] / n) * n);
}

// Chạm để dừng trang đang trôi (điện thoại) KHÔNG tính là bấm mở thẻ (Local Cinema SCROLL_GUARD).
// Trước chỉ chặn click trong 350ms sau lần cuộn cuối ⇒ chạm GIỮ để dừng rồi mới thả (> 350ms) vẫn mở nhầm (anh Thai
// 2026-12-09). Giờ: chạm xuống lúc trang còn đang trôi (cuộn < 120ms trước) ⇒ cả cú chạm đó chỉ để dừng, giữ bao lâu cũng
// không mở, không bật menu giữ thẻ. Áp cho mọi danh sách: Video / Hình ảnh / Web (#mediaView), Thư viện, Lịch sử truyện.
let mLastScroll = 0, mStopTap = false;
const M_TAP_LISTS = '#mediaView, #libView, #histView';
addEventListener('scroll', () => { mLastScroll = Date.now(); }, { passive: true, capture: true });
document.addEventListener('touchstart', () => { mStopTap = Date.now() - mLastScroll < 120; }, { passive: true, capture: true });
document.addEventListener('click', (e) => {
  const stop = mStopTap || Date.now() - mLastScroll < 350;
  mStopTap = false;
  if (stop && e.target.closest(M_TAP_LISTS) && e.target.closest('a, button, [data-uid], .mcard, .fcard')) { e.preventDefault(); e.stopPropagation(); }
}, true);

// Rê chuột 500ms trên thẻ video mp4 ⇒ xem trước tắt tiếng từ ~30% (HLS bỏ qua: phải nạp hls.js cho từng thẻ)
let mHoverT;
document.addEventListener('mouseover', (e) => {
  const card = e.target.closest('.mv .mcard:not([data-album])');
  if (!card || card.querySelector('video') || matchMedia('(hover: none)').matches) return;
  const v = M.data.video && M.data.video.byId.get(card.dataset.id);
  if (!v || v.kind !== 'mp4' || v.expire || !v.media) return;
  clearTimeout(mHoverT);
  mHoverT = setTimeout(() => {
    const vid = document.createElement('video');
    vid.muted = true; vid.loop = true; vid.playsInline = true; vid.preload = 'metadata';
    vid.src = mP(v.src, v.media) + (v.dur ? `#t=${Math.floor(v.dur * 0.3)}` : '');
    vid.oncanplay = () => vid.classList.add('on');
    card.querySelector('.thumb').appendChild(vid);
    vid.play().catch(() => {});
    card.addEventListener('mouseleave', () => { vid.pause(); vid.removeAttribute('src'); vid.load(); vid.remove(); }, { once: true });
  }, 500);
});
document.addEventListener('mouseout', (e) => { if (e.target.closest('.mv .mcard')) clearTimeout(mHoverT); });

// Menu thẻ (chuột phải / nhấn giữ): Yêu thích, Bỏ khỏi lịch sử, Mở trang nguồn
const mMenu = document.createElement('div');
mMenu.className = 'cmenu'; mMenu.hidden = true;
document.body.appendChild(mMenu);
const mMenuClose = () => { mMenu.hidden = true; };
document.addEventListener('pointerdown', (e) => { if (!mMenu.hidden && !mMenu.contains(e.target)) mMenuClose(); }, true);
addEventListener('scroll', mMenuClose, { passive: true });
function mShowMenu(card, x, y) {
  const kind = card.dataset.album ? 'img' : 'video';
  const v = M.data[kind] && M.data[kind].byId.get(card.dataset.id);
  if (!v) return;
  mMenu.innerHTML = `<div class="cm-t"${mVi(v)}>${esc(v.title)}</div>
    <button data-a="fav">${icon('heart', 'sm')} ${mFavOn(mFavId(v)) ? 'Bỏ yêu thích' : 'Yêu thích'}${v.drama && !(v._ser && M.data.video.eps.get(mDramaKey(v))?.length === 1) ? ' cả bộ' : ''}</button>
    ${mH(v.id) ? `<button data-a="rm">${icon('x', 'sm')} Xoá khỏi lịch sử</button>` : ''}
    <button data-a="mv">${icon('folder', 'sm')} Chuyển vào thư mục…</button>
    <button data-a="hid">${mHidOn(v) ? icon('eye', 'sm') + ' Hiện lại trong danh sách' : icon('eyeOff', 'sm') + ' Ẩn khỏi danh sách'}${v.drama && !(v._ser && M.data.video.eps.get(mDramaKey(v))?.length === 1) ? ' (cả bộ)' : ''}</button>
    ${v.page || v.pg ? `<button data-a="src">${icon('globe', 'sm')} Mở trang nguồn</button>` : ''}`;
  mMenu.hidden = false;
  mMenu.style.left = Math.max(8, Math.min(x, innerWidth - mMenu.offsetWidth - 8)) + 'px';
  mMenu.style.top = Math.max(8, Math.min(y, innerHeight - mMenu.offsetHeight - 8)) + 'px';
  mMenu.querySelectorAll('[data-a]').forEach((b) => (b.onclick = () => {
    mMenuClose();
    const a = b.dataset.a;
    if (a === 'fav') mToggle(a, mFavId(v));
    else if (a === 'rm') { histDel(['m:' + v.id]); mRoute(); }
    else if (a === 'src' && v.page) window.open(v.page, '_blank', 'noopener');
    else if (a === 'src') {
      // bộ ảnh: danh sách chỉ có cờ pg (media_proxy._slim_img) ⇒ mở tab ngay lúc bấm (khỏi bị chặn popup) rồi lấy link
      const w = window.open('', '_blank');
      fetch(mU(`/media/item/${v.id}`)).then((r) => r.json()).then((j) => {
        if (!j.page || !w) { w && w.close(); return; }
        v.page = j.page; w.opener = null; w.location.href = j.page;
      }).catch(() => w && w.close());
    }
    else if (a === 'mv') mMoveModal(kind, v);
    else if (a === 'hid') { const on = !mHidOn(v); mHidSet(v, on); showToast(on ? 'Đã ẩn · xem lại ở menu ⋯ > Mục đã ẩn' : 'Đã hiện lại', 'success'); }
  }));
}
document.addEventListener('contextmenu', (e) => {
  const card = e.target.closest('.mv .mcard');
  if (!card) return;
  e.preventDefault();
  mShowMenu(card, e.clientX, e.clientY);
});
{ // nhấn giữ 550ms (điện thoại)
  let t = null, sx = 0, sy = 0, fired = false;
  document.addEventListener('touchstart', (e) => {
    const card = e.target.closest('.mv .mcard');
    if (!card || e.touches.length > 1 || mStopTap) return; // chạm để dừng trang đang trôi ⇒ không bật menu
    fired = false; sx = e.touches[0].clientX; sy = e.touches[0].clientY;
    t = setTimeout(() => { fired = true; mShowMenu(card, sx, sy); }, 550);
  }, { passive: true });
  document.addEventListener('touchmove', (e) => { if (t && Math.hypot(e.touches[0].clientX - sx, e.touches[0].clientY - sy) > 10) { clearTimeout(t); t = null; } }, { passive: true });
  document.addEventListener('touchend', () => { clearTimeout(t); t = null; }, { passive: true });
  document.addEventListener('click', (e) => { if (fired && e.target.closest('.mv .mcard')) { fired = false; e.preventDefault(); e.stopPropagation(); } }, true);
  // iPhone: giữ thẻ ⇒ iOS nhấc ảnh / link lên để kéo-thả (ảnh phóng to bay theo ngón tay) ⇒ chặn
  document.addEventListener('dragstart', (e) => {
    if (matchMedia('(hover: none)').matches && e.target.closest && e.target.closest('.mv .mcard')) e.preventDefault();
  });
}

// =====================================================================
// Trang danh sách / thư mục (Local Cinema renderList)
// =====================================================================
const M_GENRE_TOP = 16;
// Bộ lọc theo trường của nguồn (hentaivs: Kiểm duyệt / Loại phim / Năm) — đặt từ link ở trang chi tiết video
const M_FACETS = [['censor', 'Kiểm duyệt'], ['vtype', 'Loại phim'], ['year', 'Năm']];
function mSortTabs(kind, sort, modelMode, link) {
  const sorts = M_SORTS[kind], pair = M_SORT_PAIR[kind] || {};
  const back = Object.fromEntries(Object.entries(pair).map(([a, b]) => [b, a]));
  return Object.keys(sorts).filter((k) => !back[k]).map((k) => {
    const alt = pair[k], on = !modelMode && (sort === k || sort === alt);
    const cur = on && sort === alt ? alt : k;               // chiều đang hiện trên nút
    const to = on && alt ? (sort === k ? alt : k) : k;      // bấm nút đang chọn ⇒ đảo chiều
    const ic = k === 'random' ? icon('shuffle', 'sm') + ' ' : '';
    return `<a class="tab ${on ? 'active' : ''}" href="${esc(link({ sort: to, page: 1, seed: to === 'random' ? mNewSeed() : '' }))}"${alt ? ` title="Bấm lần nữa để đảo chiều"` : ''}>${ic}${sorts[cur]}${alt ? ' ⇅' : ''}</a>`;
  }).join('');
}
function mRenderList(kind, params, root) {
  const { all, tree } = M.data[kind], PER = mFitPer(kind, root), K = KINDS[kind];
  const f = tree.has(params.get('f') || '') ? params.get('f') || '' : '';
  const q = params.get('q') || '';
  const g = capTags((params.get('g') || '').split(',').filter(Boolean)); // tag đang chọn: phải có ĐỦ các tag
  const sorts = M_SORTS[kind];
  const sort = sorts[params.get('sort')] ? params.get('sort') : 'new';
  const directCount = all.filter((v) => mAt(v, f)).length;
  const onlyDefault = !!f && directCount > 0 && !q && !g.length;
  const only = params.has('only') ? params.get('only') === '1' : onlyDefault;
  const page = Math.max(1, +params.get('page') || 1);
  const modelMode = params.get('mode') === 'model' && mModelPar(kind, f) === f; // BuonDua: lưới thẻ người mẫu

  const words = mNorm(q).split(/\s+/).filter(Boolean);
  const fd = q && mFindGet(q); // server tìm cả bản dịch; chưa trả lời ⇒ tạm tìm theo tên gốc, có thì vẽ lại
  if (q && !fd) { const h0 = location.hash; mFind(q).then((d) => { if (d && location.hash === h0) mRoute(); }); }
  const qOk = (v) => !words.length || (fd ? fd[kind].has(v.id) : words.every((w) => mSearchNorm(v).includes(w)));
  const gOk = (v) => !g.length || g.every((x) => v.tags && v.tags.includes(x));
  const fx = Object.fromEntries(M_FACETS.map(([k]) => [k, params.get(k) || '']));
  const fxOk = (v, skip) => M_FACETS.every(([k]) => k === skip || !fx[k] || String(v[k] ?? '') === fx[k]);
  const base = (sort === 'name' ? mByName(all) : all).filter((v) => (only ? mAt(v, f) : mIn(v, f)) && qOk(v));
  let list = base.filter((v) => fxOk(v));
  const tagBase = list.filter((v) => v.tags && v.tags.length);
  list = list.filter(gOk);
  // số bộ bị gộp trong thư mục đang mở (đếm cả khi đang tắt gộp, để ô bật / tắt vẫn hiện)
  const dupN = kind === 'img' || kind === 'video' ? M.data[kind].raw.filter((v) => v.dupOf && !mHidOn(v) && (only ? mAt(v, f) : mIn(v, f))).length : 0;
  const hideKey = 'mv-hidedone-' + kind, hideDone = lsGet(hideKey) === '1';
  if (hideDone) list = list.filter((v) => !mDone(mH(v.id)));
  list = kind === 'video' ? mDramaCollapse(list) : [...list];
  const cmp = {
    new: (a, b) => (b.upd || b.at || 0) - (a.upd || a.at || 0), old: (a, b) => (a.upd || a.at || 0) - (b.upd || b.at || 0),
    views: (a, b) => (b.views || 0) - (a.views || 0), likes: (a, b) => (b.likes || 0) - (a.likes || 0),
    long: (a, b) => (b.dur || b._dur || 0) - (a.dur || a._dur || 0), short: (a, b) => (a.dur || a._dur || 1e9) - (b.dur || b._dur || 1e9),
    many: (a, b) => (b.count || 0) - (a.count || 0), few: (a, b) => (a.count || 1e9) - (b.count || 1e9),
  }[sort];
  const seed = sort === 'random' ? +params.get('seed') || 1 : '';
  if (sort === 'random') {
    const r = mSeeded(seed % 2147483646 + 1);
    for (let i = list.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; }
  } else if (cmp) list.sort(cmp);

  const pages = Math.max(1, Math.ceil(list.length / PER)), cur = Math.min(page, pages);
  const items = list.slice((cur - 1) * PER, cur * PER);
  const link = (o) => {
    const p = new URLSearchParams({ f, q, g: g.join(','), ...fx, sort, page: cur, only: only === onlyDefault ? '' : only ? '1' : '0', seed, ...o });
    for (const k of [...p.keys()]) if (!p.get(k)) p.delete(k);
    return K.base + '?' + p;
  };
  const subs = [...(tree.get(f)?.children || [])].sort((a, b) => M_COLL.compare(mLast(a), mLast(b)));
  const firstView = !q && !g.length && !M_FACETS.some(([k]) => params.get(k)) && cur === 1;

  // Hàng tag: đếm trên danh sách đã lọc ⇒ chọn thêm là thu hẹp; mặc định 16 tag nhiều nhất + "Tất cả tag" (Local Cinema)
  let tagHtml = '';
  if (tagBase.length) {
    const cnt = new Map(g.map((x) => [x, 0]));
    for (const v of tagBase) if (gOk(v)) for (const x of v.tags) cnt.set(x, (cnt.get(x) || 0) + 1);
    const chips = [...cnt].filter(([x, n]) => n || g.includes(x)).sort((a, b) => g.includes(b[0]) - g.includes(a[0]) || M_COLL_BASE.compare(a[0], b[0]));
    const top = new Set([...chips].sort((a, b) => b[1] - a[1]).slice(0, M_GENRE_TOP).map(([x]) => x));
    const open = sessionStorage.getItem('mv-gopen') === '1';
    const tog = (x) => link({ g: (g.includes(x) ? g.filter((y) => y !== x) : [...g, x]).join(','), page: 1 });
    tagHtml = `<div class="gbox ${open ? 'open' : ''}" id="mgBox"><div class="tabs genres">${g.length ? `<a class="tab" href="${esc(link({ g: '', page: 1 }))}">${icon('x', 'sm')} Bỏ chọn</a>` : ''}${
      // Thu gọn ⇒ chỉ dựng tag đang hiện (16 nhiều nhất + đang chọn): trước đây dựng đủ 5–10 nghìn tag rồi ẩn bằng CSS,
      // A10 mất 2–3 giây mỗi lần vẽ (anh Thai 2026-12-22). Bấm "Tất cả tag" ⇒ mRoute vẽ lại với đủ tag
      (open ? chips : chips.filter(([x]) => top.has(x) || g.includes(x))).map(([x, n]) =>
      `<a class="tab ${g.includes(x) ? 'active' : ''} ${top.has(x) || g.includes(x) ? '' : 'g-more'}" href="${esc(tog(x))}" data-g="${esc(mNorm(x))}">${g.includes(x) ? icon('check', 'sm') + ' ' : ''}${esc(x)} <span class="gn">${n}</span></a>`).join('')}</div>
      ${chips.length > M_GENRE_TOP ? `<div class="gtools"><button class="tab" id="mgMore" type="button">${open ? 'Thu gọn' : `Tất cả tag (${chips.length})`} ${icon(open ? 'chevronUp' : 'right', 'sm')}</button>
        <input id="mgFind" type="search" placeholder="Tìm tag..." autocomplete="off"></div>` : ''}</div>`;
  }

  // Bộ lọc trường: KHÔNG hiện cả hàng chip (anh Thai chốt — lọc bằng cách bấm ở trang chi tiết video);
  // chỉ hiện chip đang chọn để bấm bỏ lọc
  const facetHtml = M_FACETS.filter(([k]) => fx[k]).map(([k, label]) =>
    `<div class="tabs genres facet"><span class="facet-h">${label}</span><a class="tab active" href="${esc(link({ [k]: '', page: 1 }))}">${icon('check', 'sm')} ${esc(fx[k])} ${icon('x', 'sm')}</a></div>`).join('');

  // Lịch sử xem / đọc (5 gần nhất trong thư mục đang mở, gồm cả mục đã xem hết)
  const resume = firstView && !modelMode ? Object.entries(hist).filter(([k, h]) => k.startsWith('m:') && !h.del && (mPartial(h) || mDone(h)))
    .map(([k, h]) => [M.data[kind].byId.get(k.slice(2)), h]).filter(([v]) => v && mIn(v, f) && !mHidOn(v)) // mục đã ẩn: chỉ còn ở trang Lịch sử
    .sort((a, b) => b[1].t - a[1].t).slice(0, 5) : [];
  const gridCls = 'mgrid' + (kind === 'img' ? ' album' : '');

  root.innerHTML = `
    ${mCrumbs(kind, f)}
    ${resume.length ? `<div class="row-head"><h2 class="section-h">${icon('play', 'fill sm')} ${K.resume}</h2><a href="${K.base}/history">Xem tất cả ${icon('arrowRight', 'sm')}</a></div>
      <div class="${gridCls} resume">${resume.map(([v, h]) => mItem(kind, v, true, kind === 'video' ? mResumeSub(h) : '')).join('')}</div>` : ''}
    ${subs.length && firstView ? mFoldersHtml(kind, f, subs) : ''}
    <div class="toolbar">
      <h1>${q ? `Kết quả: “${esc(q)}”` : g.length ? esc(g.join(' + ')) : f ? esc(mLast(f)) : K.allLabel}</h1><span class="count">${modelMode ? `${tree.get(f).children.size} ${M_PICK[f].toLowerCase()}` : `${list.length} ${K.unit}`}</span>
      ${subs.length && directCount ? `<label class="toggle"><input type="checkbox" id="mOnly" ${only ? 'checked' : ''}> Chỉ thư mục này (${directCount})</label>` : ''}
      <label class="toggle"><input type="checkbox" id="mHideDone" ${hideDone ? 'checked' : ''}> ${kind === 'img' ? 'Ẩn bộ đã đọc' : 'Ẩn video đã xem'}</label>
      ${dupN ? `<label class="toggle" title="${kind === 'img' ? 'E-hentai: cùng truyện nhiều bản (khác ngôn ngữ / tải lại) ⇒ chỉ hiện 1 bản, ưu tiên tiếng Anh' : 'JAV: cùng mã phim nhiều bản ⇒ chỉ hiện 1 bản, ưu tiên RM ⇒ bản thường ⇒ SUB'}"><input type="checkbox" id="mDedup" ${mDedupOn(kind) ? 'checked' : ''}> Gộp bản trùng (${dupN})</label>` : ''}
      <span class="spacer"></span>
      <div class="tabs">${mModelTabHtml(kind, f, modelMode)}${mSortTabs(kind, sort, modelMode, link)}</div>
    </div>
    ${mFindTabs(q, kind, list.length)}
    ${facetHtml}
    ${modelMode ? '' : tagHtml}
    ${modelMode ? mModelGridHtml(kind, f, sort) : items.length ? `<div class="${gridCls}">${items.map((v) => mItem(kind, v, !mAt(v, f))).join('')}</div>` : `<div class="empty">${all.length ? 'Không có mục nào khớp.' : K.empty + '<br><small>Chạy _Tool/9. Lấy link video ảnh.bat để lấy link.</small>'}</div>`}
    ${modelMode ? '' : mPager(cur, pages, (n) => link({ page: n }))}`;
  mBindPager(root);
  mWatchThumbs(root);
  // Ô tìm trên header (mHeadSuggest / mHeadCommit): đang mở thư mục ⇒ tìm trong thư mục đó
  $('searchInput').value = q;
  if (f) $('searchInput').placeholder = `Tìm trong “${mLast(f)}”...`;
  $('mHideDone').onchange = (e) => { lsSet(hideKey, e.target.checked ? '1' : '0'); mRoute(); };
  if ($('mDedup')) $('mDedup').onchange = (e) => { lsSet('mv-dedup-' + kind, e.target.checked ? '1' : '0'); mRefold(); mRoute(); };
  if ($('mOnly')) $('mOnly').onchange = (e) => { location.hash = link({ only: e.target.checked === onlyDefault ? '' : e.target.checked ? '1' : '0', page: 1 }); };
  if ($('mgMore')) {
    $('mgMore').onclick = () => { sessionStorage.setItem('mv-gopen', sessionStorage.getItem('mv-gopen') === '1' ? '0' : '1'); mRoute(); };
    $('mgFind').oninput = () => { const w = mNorm($('mgFind').value.trim()); root.querySelectorAll('#mgBox .tab[data-g]').forEach((a) => { a.hidden = !!w && !a.dataset.g.includes(w); }); };
  }
}
const mResumeSub = (h) => mDone(h) ? `${icon('check', 'sm')} Đã xem hết · ${mDur(h.d)}` : `Đã xem ${mDur(h.pos)} / ${mDur(h.d)} · ${Math.round(mPct(h) * 100)}%`;

// =====================================================================
// Lịch sử + Yêu thích của 2 mode
// =====================================================================
const M_HTABS = { all: 'Tất cả', partial: 'Đang xem dở', done: 'Đã xem xong' };
function mDay(ms) {
  const d = new Date(ms); d.setHours(0, 0, 0, 0);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((today - d) / 864e5);
  return diff === 0 ? 'Hôm nay' : diff === 1 ? 'Hôm qua' : d.toLocaleDateString('vi-VN', { weekday: 'long', day: '2-digit', month: '2-digit', year: 'numeric' });
}
function mRenderHistory(kind, params, root) {
  const K = KINDS[kind], { byId } = M.data[kind], PER = mFitPer(kind, root);
  const tab = M_HTABS[params.get('tab')] ? params.get('tab') : 'all';
  const lbl = (s) => (kind === 'img' ? s.replace('xem', 'đọc') : s);
  let list = Object.entries(hist).filter(([k, h]) => k.startsWith('m:') && !h.del && byId.has(k.slice(2))).map(([k, h]) => [byId.get(k.slice(2)), h]).sort((a, b) => b[1].t - a[1].t);
  const total = list.length;
  if (tab === 'partial') list = list.filter(([, h]) => mPartial(h));
  if (tab === 'done') list = list.filter(([, h]) => mDone(h));
  const pages = Math.max(1, Math.ceil(list.length / PER)), cur = Math.min(Math.max(1, +params.get('page') || 1), pages);
  const items = list.slice((cur - 1) * PER, cur * PER);
  const link = (o) => K.base + '/history?' + new URLSearchParams({ tab, page: cur, ...o });
  const groups = [];
  for (const [v, h] of items) {
    const label = mDay(h.t);
    if (!groups.length || groups[groups.length - 1].label !== label) groups.push({ label, items: [] });
    groups[groups.length - 1].items.push([v, h]);
  }
  const gridCls = 'mgrid' + (kind === 'img' ? ' album' : '');
  root.innerHTML = `
    ${mCrumbs(kind, '', lbl('Lịch sử xem'))}
    <div class="toolbar">
      <h1>${icon('history')} ${lbl('Lịch sử xem')}</h1><span class="count">${list.length} ${K.unit}</span>
      <span class="spacer"></span>
      <div class="tabs">${Object.entries(M_HTABS).map(([k, l]) => `<a class="tab ${k === tab ? 'active' : ''}" href="${esc(link({ tab: k, page: 1 }))}">${lbl(l)}</a>`).join('')}</div>
      ${total ? `<button class="icon-btn" id="mClear">${icon('trash')} Xoá tất cả</button>` : ''}
    </div>
    ${groups.length ? groups.map((gr) => `<h3 class="day-h">${gr.label}</h3>
      <div class="${gridCls}">${gr.items.map(([v, h]) => `<div class="mhcard">
        ${mItem(kind, v, true, `${mDone(h) ? icon('check', 'sm') + ' ' + lbl('Đã xem xong') : kind === 'img' ? `Trang ${h.pos + 1}/${h.d}` : mResumeSub(h)} · ${new Date(h.t).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}`)}
        <button class="rm" data-rm="${v.id}" title="Xoá khỏi lịch sử">${icon('x', 'sm')}</button></div>`).join('')}</div>`).join('') : `<div class="empty">Chưa có lịch sử.</div>`}
    ${mPager(cur, pages, (n) => link({ page: n }))}`;
  mBindPager(root);
  mWatchThumbs(root);
  root.querySelectorAll('[data-rm]').forEach((b) => (b.onclick = () => { histDel(['m:' + b.dataset.rm]); mRoute(); }));
  if ($('mClear')) $('mClear').onclick = () => {
    if (!confirm(lbl('Xoá toàn bộ lịch sử xem?'))) return;
    histDel(Object.keys(hist).filter((k) => k.startsWith('m:') && byId.has(k.slice(2))));
    mRoute();
  };
}
function mRenderFav(kind, params, root) {
  const K = KINDS[kind], { byId, eps } = M.data[kind], PER = mFitPer(kind, root);
  const item = (u) => { // khoá ♡ ⇒ thẻ; ♡ bộ phim ⇒ thẻ gộp cả bộ
    if (!u.startsWith('m:drama:')) return u.startsWith('m:') && byId.get(u.slice(2));
    const e = eps.get(u.slice(8));
    return e && mDramaCollapse([e[0]])[0];
  };
  const favAll = favList().map(item).filter(Boolean), modelAll = mModelFavs(kind);
  const cnt = new Map(); // nguồn ⇒ số mục yêu thích
  for (const x of [...favAll.map(mSrcOf), ...modelAll.map((p) => p.split('/')[0])]) cnt.set(x, (cnt.get(x) || 0) + 1);
  const src = M.data[kind].tree.has(params.get('s') || '') ? params.get('s') || '' : '';
  if (src && !cnt.has(src)) cnt.set(src, 0);
  const list = src ? favAll.filter((v) => mSrcOf(v) === src) : favAll;
  const models = src ? modelAll.filter((p) => p.split('/')[0] === src) : modelAll;
  const tab = (x, label, n) => `<a class="tab ${x === src ? 'active' : ''}" href="${esc(mFavHref(kind, x))}">${esc(label)} <span class="gn">${n}</span></a>`;
  const srcTabs = cnt.size > 1 || src ? `<div class="tabs genres" style="margin:4px 0 14px">${tab('', 'Tất cả', favAll.length + modelAll.length)}${[...cnt].sort((a, b) => b[1] - a[1] || M_COLL.compare(a[0], b[0])).map(([x, n]) => tab(x, capName(x), n)).join('')}</div>` : '';
  const alts = new Map();
  for (const p of models) for (const [k, v] of mModelCovers(kind, p.slice(0, p.lastIndexOf('/')))) if (k === p) alts.set(k, v);
  const pages = Math.max(1, Math.ceil(list.length / PER)), cur = Math.min(Math.max(1, +params.get('page') || 1), pages);
  root.innerHTML = `
    ${mCrumbs(kind, '', 'Yêu thích')}
    ${srcTabs}
    ${models.length ? `<h2 class="section-h">${icon('user', 'sm')} ${kind === 'img' ? 'Người mẫu' : 'Diễn viên'} yêu thích (${models.length})</h2>
      <div class="mgrid${kind === 'img' ? ' album' : ''}">${models.map((p) => mModelCardHtml(kind, p, alts)).join('')}</div>` : ''}
    <div class="toolbar"><h1>${icon('heart')} Yêu thích${src ? ' · ' + esc(capName(src)) : ''}</h1><span class="count">${list.length} ${K.unit}</span></div>
    ${list.length ? `<div class="mgrid${kind === 'img' ? ' album' : ''}">${list.slice((cur - 1) * PER, cur * PER).map((v) => mItem(kind, v, true)).join('')}</div>`
      : models.length ? '' : `<div class="empty">Chưa có mục yêu thích nào${src ? ' ở ' + esc(capName(src)) : ''}.<br><small>Bấm ♡ trên thẻ, hoặc giữ thẻ / chuột phải.</small></div>`}
    ${mPager(cur, pages, (n) => mFavHref(kind, src, n))}`;
  mBindPager(root);
  mWatchThumbs(root);
}

// Trang ⋯ > Mục đã ẩn: video / bộ ảnh đã ẩn khỏi danh sách ⇒ nút mắt trên thẻ / "Hiện lại tất cả" để bỏ ẩn
function mRenderHidden(kind, params, root) {
  const K = KINDS[kind], PER = mFitPer(kind, root);
  const list = kind === 'video' ? mDramaCollapse(M.data[kind].hidden) : M.data[kind].hidden;
  const pages = Math.max(1, Math.ceil(list.length / PER)), cur = Math.min(Math.max(1, +params.get('page') || 1), pages);
  const link = (o) => K.base + '/hidden?' + new URLSearchParams({ page: cur, ...o });
  const tab = (k) => `<a class="tab ${k === kind ? 'active' : ''}" href="${KINDS[k].base}/hidden">${KINDS[k].label} <span class="gn">${M.data[k] ? M.data[k].hidden.length : ''}</span></a>`;
  root.innerHTML = `
    ${mCrumbs(kind, '', 'Mục đã ẩn')}
    <div class="toolbar">
      <h1>${icon('eyeOff')} Mục đã ẩn</h1><span class="count">${list.length} ${K.unit}</span>
      <span class="spacer"></span>
      <div class="tabs">${tab('video')}${tab('img')}</div>
      ${list.length ? `<button class="icon-btn" id="mUnhideAll">${icon('eye')} Hiện lại tất cả</button>` : ''}
    </div>
    ${list.length ? `<div class="mgrid${kind === 'img' ? ' album' : ''}">${list.slice((cur - 1) * PER, cur * PER).map((v) => `<div class="mhcard">
        ${mItem(kind, v, true)}
        <button class="rm" data-unhide="${v.id}" title="Hiện lại trong danh sách">${icon('eye', 'sm')}</button></div>`).join('')}</div>`
      : `<div class="empty">Chưa ẩn ${kind === 'img' ? 'bộ ảnh' : 'video'} nào.<br><small>Giữ thẻ / chuột phải ⇒ "Ẩn khỏi danh sách".</small></div>`}
    ${mPager(cur, pages, (n) => link({ page: n }))}`;
  mBindPager(root);
  mWatchThumbs(root);
  const byId = M.data[kind].byId;
  root.querySelectorAll('[data-unhide]').forEach((b) => (b.onclick = () => mHidSet(byId.get(b.dataset.unhide), false)));
  if ($('mUnhideAll')) $('mUnhideAll').onclick = () => {
    if (!confirm(`Hiện lại tất cả ${list.length} ${K.unit} đã ẩn?`)) return;
    histDel([...new Set(M.data[kind].hidden.map((v) => 'mh:' + mFavId(v)))]);
    mRefold(); mRoute();
  };
}

// =====================================================================
// Trang xem video (Local Cinema renderWatch)
// =====================================================================
const mSeriesKey = (x) => x._sk ??= mNorm(x.title).replace(/\d+/g, ' ').replace(/[^a-z\u0080-￿]+/g, ' ').trim();
function mSeriesNav(all, v) {
  const key = mSeriesKey(v);
  if (key.length < 3) return {};
  const s = all.filter((x) => mSeriesKey(x) === key).sort(mNat), i = s.indexOf(v);
  const after = s.slice(i + 1), before = s.slice(0, i).reverse(), same = (x) => x.f === v.f;
  const other = (x) => x.title !== v.title && /\d/.test(x.title) && /\d/.test(v.title);
  return { prev: before.find(same) || before.find(other), next: after.find(same) || after.find(other) };
}
function mRelated(all, v, n) {
  const key = mSeriesKey(v);
  const series = key.length >= 3 ? all.filter((x) => x.id !== v.id && mSeriesKey(x) === key).sort(mNat) : [];
  const after = series.filter((x) => mNat(x, v) > 0), before = series.filter((x) => mNat(x, v) <= 0);
  const eps = [after[0], before[before.length - 1], ...after.slice(1), ...before.slice(0, -1).reverse()].filter(Boolean);
  const inS = new Set(eps.map((x) => x.id));
  const parent = v.f.split('/').slice(0, -1).join('/');
  const words = new Set(mNorm(v.title).split(/[^a-z0-9]+/).filter((w) => w.length > 2));
  const tags = new Set(v.tags || []);
  const r = mSeeded(parseInt(v.id.slice(0, 8), 16) % 2147483646 + 1);
  const rest = all.filter((x) => x.id !== v.id && !inS.has(x.id) && (mIn(x, parent) || (x.tags || []).some((t) => tags.has(t))))
    .map((x) => ({ x, s: (x.f === v.f ? 10 : mIn(x, parent) ? 3 : 0) + (x.tags || []).filter((t) => tags.has(t)).length * 2
      + mNorm(x.title).split(/[^a-z0-9]+/).filter((w) => words.has(w)).length + r() }))
    .sort((a, b) => b.s - a.s).slice(0, n).map((o) => o.x);
  return [...eps, ...rest].slice(0, n);
}

// Link mới cho video link hết hạn (server gọi resolve() của nguồn)
// ---- Phụ đề tiếng Việt (2026-12-12) — 2 cách, phim nào có file thì dùng file:
// 1) File làm sẵn: _Tool/6-Đọc truyện TTS/video_sub.py chạy trên PC (OCR phụ đề cứng Trung/Anh + Google Dịch) ⇒
//    Media/sub/<id>.vtt. Khớp giờ chuẩn. Nạp qua blob: ⇒ không vướng CORS (server khác cổng / tunnel).
// 2) Trực tiếp (phim chưa có file / đoạn chưa xem): đang phát thì cứ SUB_TICK ms chụp dải đáy khung hình (canvas), chữ trắng đổi ⇒ gửi
//    JPEG lên /media/lens/sub (server: Google Lens đọc chữ + Google Dịch dòng tiếng Trung) ⇒ hiện câu Việt. Trễ ~0,3–2s.
//    Nguồn chặn đọc khung hình (canvas "bẩn") ⇒ báo trên nút, thôi chụp. Câu dịch xong được LƯU về server
//    (/media/sub/live/<id> ⇒ Media/sub/<id>.vtt có dòng NOTE live) ⇒ lần sau đoạn đã xem dùng file, khỏi dịch lại.
// Cả 2 hiện bằng TextTrack của trình duyệt (tự khớp khung hình, chạy cả toàn màn hình), đặt đè lên dòng chữ Trung.
// Sửa từ dịch sai: "Đổi từ khi đọc" (reader.js sayShow, hist "say:" — đồng bộ mọi máy) áp cho cả 2.
// Dịch trực tiếp: chụp 4 lần/giây, ảnh rộng 640 (chữ Trung vẫn ~25px, Lens đọc tốt, gửi nhẹ hơn), tối đa 2 ảnh đang chờ Lens cùng lúc
// điện thoại (màn cảm ứng): 2,5 lần/giây — chụp khung hình tốn CPU, dày quá làm phim / tiếng đọc giật
const SUB_Y0 = 0.70, SUB_X0 = 0.12, SUB_X1 = 0.88, SUB_W = 640, SUB_TICK = matchMedia('(pointer: coarse)').matches ? 400 : 250, SUB_PAR = 2;
const subOn = () => localStorage.getItem('m-sub') !== '0';
// Dời phụ đề lên / xuống (nút ▲ ▼, nhớ cho mọi phim): cộng thêm vào vị trí dòng (% chiều cao khung hình) của từng câu
const subDy = () => +localStorage.getItem('m-suby') || 0;
function subPlace(q, base) {   // base: % từ đỉnh khung hình (null ⇒ để đáy)
  q._base = base == null ? 88 : base;
  q.snapToLines = false;
  q.line = Math.max(0, Math.min(92, q._base + subDy()));
}
const subFix = (t) => (typeof sayShow === 'function' ? sayShow(t) : t);
// Đọc to câu phụ đề bằng giọng Google tiếng Việt (nút 🔊, nhớ cho mọi phim). Tải mp3 qua đường đọc của trình đọc truyện
// (reader.js TTS_FETCH: server /tts hoặc trạm Cloudflare — có CORS) ⇒ blob ⇒ <audio> giữ cao độ khi đọc nhanh.
// Câu dài hơn thời gian hiện ⇒ tự đọc nhanh lên (≤ 2x); câu mới tới ⇒ cắt câu cũ; đang đọc ⇒ phim nhỏ tiếng 30%.
const subTtsOn = () => localStorage.getItem('m-subtts') === '1';
// Tốc độ nền người dùng chọn ở menu ⋯ (2026-12-16): câu nào cũng đọc ít nhất chừng này, câu dài tự nhanh thêm tới subRateMax()
const SUB_RATES = [1, 1.05, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2, 2.25, 2.5], SUB_RATE_DEF = 1.4;
// Đồng bộ mọi máy qua hist "set:subrate" (anh Thai 2026-12-18: chỉnh ở máy này, máy kia cũng đổi); chưa chọn ⇒ SUB_RATE_DEF
// (bỏ bản cũ localStorage 'm-subrate' — mỗi máy 1 giá trị, không theo được mặc định mới)
const subRate = () => { const r = +histGet('set:subrate')?.v; return SUB_RATES.includes(r) ? r : SUB_RATE_DEF; };
const subRateMax = () => Math.max(1.7, subRate());   // tự nhanh thêm tối đa 1.7x; chọn nền cao hơn (tới 2.5x, anh Thai 2026-12-26) ⇒ theo mức đã chọn
(() => {
  const sel = document.getElementById('subRateSel');
  if (!sel) return;
  sel.innerHTML = SUB_RATES.map((r) => `<option value="${r}">${r}x</option>`).join('');
  sel.value = subRate();
  document.getElementById('subRateRow').addEventListener('click', (e) => e.stopPropagation());   // đang chọn ⇒ menu đừng đóng
  addEventListener('histchange', () => { sel.value = subRate(); });   // máy khác vừa đổi ⇒ ô chọn theo
  sel.onchange = () => {
    histSet('set:subrate', { v: +sel.value });
    if (M.subEl && M.subEl.dataset.busy) M.subEl.playbackRate = subRate();   // câu đang đọc đổi luôn cho dễ so
  };
})();
// 1 bộ đọc cho mỗi video, nghe MỌI track (file + trực tiếp) (2026-12-12, sửa "khựng" trên điện thoại):
// - câu mới tới khi câu cũ chưa đọc xong ⇒ KHÔNG cắt ngang (nghe giật cục): đọc nhanh dần câu cũ cho xong rồi đọc câu mới
//   (giữ tối đa 3 câu chờ, đọc nối 1 hơi; quá hạn thì bỏ, khỏi dồn ứ)
// - tốc độ tính theo ĐỘ DÀI THẬT của file tiếng / thời gian câu còn hiện, tối đa 1.7x hoặc mức nền đã chọn (nhanh hơn nữa điện thoại méo tiếng)
// - tải trước câu sắp tới (10s tới) của file phụ đề ⇒ tới câu là đọc ngay; cùng câu vừa đọc trong 8s ⇒ không đọc lại
// iPhone: 1 loa chỉ được tự phát nếu đã từng play() TRONG LÚC người dùng chạm (reader.js unlockPool) ⇒ trước đây mỗi câu 1 loa
// mới ⇒ iPhone chặn ⇒ "đọc 3–4 câu rồi kẹt". Giờ dùng 1 loa duy nhất cho mọi câu / mọi phim, mở khoá ở lần chạm đầu tiên
// (chạm nút phát phim, nút đọc phụ đề... bất kỳ đâu trên trang) rồi chỉ đổi file tiếng.
const SUB_SILENT = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
function mSubSpeaker() {
  if (M.subEl) return M.subEl;
  const el = (M.subEl = new Audio());
  el.preservesPitch = el.webkitPreservesPitch = true;
  const unlock = () => {
    if (el.dataset.busy || !subTtsOn()) return;   // đang đọc ⇒ đã mở khoá, khỏi đụng
    if (!el.dataset.ok) { el.src = SUB_SILENT; el.play().then(() => { el.dataset.ok = '1'; }, () => {}); el.pause(); }
  };
  ['touchend', 'click', 'keydown'].forEach((ev) => document.addEventListener(ev, unlock, { capture: true, passive: true }));
  return el;
}
function mSubTts(vid, tracks) {
  if (M.subTts && M.subTts.vid !== vid) M.subTts.stop();
  const el = mSubSpeaker();
  const cache = new Map(), base = typeof TTS_FETCH === 'string' ? TTS_FETCH : 'https://translate.googleapis.com/translate_tts?client=gtx&ie=UTF-8&tl=vi&q=';
  let au = null, auCue = null, next = [], duck = null, tok = 0, said = '', saidAt = 0, preAt = 0, loading = false, lastT = 0;
  const clean = (c) => c.text.replace(/\s*\n\s*/g, ' ').trim();
  const text = (c) => c.say || clean(c);
  // v > 0: tải lại câu bị kẹt bằng địa chỉ khác (&r=v) — iPhone thỉnh thoảng kẹt file tiếng ở 0s, tải lại đúng địa chỉ cũ kẹt y vậy
  // (reader.js ttsUrl). Tải hỏng ⇒ 10s sau mới thử lại (tải trước mỗi giây ⇒ khỏi gọi dồn khi trạm / Google đang lỗi).
  const bad = new Map();
  const get = (t, v = 0) => {
    const key = v ? t + '#' + v : t;
    if (!cache.has(key)) {
      if (Date.now() - (bad.get(key) || 0) < 10e3) return Promise.reject(new Error('vừa lỗi'));
      const ctl = new AbortController(), to = setTimeout(() => ctl.abort(), 8000);
      const p = fetch(base + encodeURIComponent(t.slice(0, 200)) + (v ? '&r=' + v : ''), { signal: ctl.signal })
        .then((r) => { if (!r.ok) throw new Error(r.status); return r.blob(); })
        .then((b) => URL.createObjectURL(b)).finally(() => clearTimeout(to));
      p.catch(() => { cache.delete(key); bad.set(key, Date.now()); });
      cache.set(key, p);
      if (cache.size > 60) { const k = cache.keys().next().value; cache.get(k).then(URL.revokeObjectURL, () => {}); cache.delete(k); }
    }
    return cache.get(key);
  };
  const unduck = () => { if (duck && Math.abs(vid.volume - duck.set) < 0.02) vid.volume = duck.v; duck = null; };
  const stop = () => {
    tok++; next = []; auCue = null; loading = false; doneTo = 0;
    if (au) { au.onended = au.onerror = null; au.pause(); au = null; }
    delete el.dataset.busy;
    unduck();
  };
  const live = (c) => c.endTime - c.startTime > 20;   // câu trực tiếp: chưa biết lúc hết (đặt 30s, hết câu thì bị gỡ)
  // Câu ngắn liền nhau ⇒ đọc GỘP 1 hơi (2026-12-16: 46% câu dài hơn 20 ký tự / giây, đọc rời từng câu không kịp, nghe giật cục):
  // câu sau bắt đầu ≤ 0,35s sau câu trước, và (câu trước hiện < 1,6s hoặc chưa hết ý: không có dấu . ? ! …) ⇒ cùng nhóm,
  // tối đa 120 ký tự / 6 giây. Nhóm = { say, startTime, endTime, t0, live }.
  const JOIN = /[.?!…]["”']?$/;
  function group(c) {
    if (live(c)) return { say: clean(c), startTime: c.startTime, endTime: Infinity, live: true, src: c, t0: Date.now() };
    const cs = [...(c.track ? c.track.cues : [])].filter((x) => !live(x)), i = cs.indexOf(c);
    const tie = (p, q) => q.startTime - p.endTime <= 0.35 && (p.endTime - p.startTime < 1.6 || !JOIN.test(clean(p)));
    // dựng nhóm từ đầu chuỗi câu dính nhau ⇒ câu nào trong nhóm cũng ra CÙNG một nhóm
    let s = i;
    while (s > 0 && cs[s - 1].startTime >= doneTo - 0.05 && tie(cs[s - 1], cs[s])) s--;   // câu đã đọc rồi ⇒ không gộp lại
    for (;;) {
      let e = s, say = clean(cs[s]);
      while (e + 1 < cs.length && tie(cs[e], cs[e + 1]) && say.length + clean(cs[e + 1]).length < 120 && cs[e + 1].endTime - cs[s].startTime <= 6) say += ' ' + clean(cs[++e]);
      if (i <= e || i < 0) {
        const nx = cs[e + 1];   // còn khoảng lặng phía sau ⇒ cho đọc tràn tối đa 1,5s, khỏi phải đọc nhanh
        return { say, startTime: cs[s].startTime, last: cs[e].endTime, endTime: Math.min(cs[e].endTime + 1.5, nx ? Math.max(nx.startTime, cs[e].endTime) : Infinity), t0: Date.now() };
      }
      s = e + 1;
    }
  }
  let doneTo = 0;   // đã đọc (hoặc đang chờ đọc) tới giây này ⇒ câu 2, 3 trong nhóm tới thì thôi; dừng / tua ⇒ về 0
  // quá hạn: câu trực tiếp > 4s từ lúc hiện; câu có giờ: trễ quá 2,5s so với lúc hết
  const stale = (g) => (g.live ? Date.now() - g.t0 > 4000 : g.endTime < vid.currentTime - 2.5);
  async function play(c, v = 0) {
    const my = ++tok, t = text(c);
    loading = true;
    let url;
    try { url = await get(t, v); } catch (e) { return done(my); }
    if (my !== tok || vid.paused || stale(c)) return done(my);
    const a = el;   // 1 loa dùng chung (iPhone) ⇒ chỉ đổi file
    a.onended = a.onerror = null;
    a.dataset.busy = '1';
    a.src = url;
    await new Promise((r) => { a.onloadedmetadata = r; setTimeout(r, 400); });
    a.onloadedmetadata = null;
    if (my !== tok || vid.paused || stale(c)) return done(my);
    const left = (c.live ? 2.5 : c.endTime - vid.currentTime + 0.4) / (next.length ? 1.25 : 1);   // câu còn hiện bao lâu; còn câu chờ ⇒ nhanh hơn
    a.playbackRate = isFinite(a.duration) && a.duration > 0 ? Math.min(subRateMax(), Math.max(subRate(), a.duration / Math.max(0.8, left))) : Math.max(1.2, subRate());
    a.onended = () => done(my);
    a.onerror = () => done(my);
    loading = false;
    au = a; auCue = c;
    if (!duck) { duck = { v: vid.volume }; vid.volume = vid.volume * 0.3; duck.set = vid.volume; }
    a.play().then(() => { a.dataset.ok = '1'; }, (e) => {
      if (e && e.name === 'NotAllowedError') M.subTtsBlocked = Date.now();   // iPhone chưa mở khoá ⇒ chạm màn hình 1 lần
      done(my);
    });
    // Gác kẹt: tiếng đứng yên 1,5s (kẹt 0s / máy tự dừng tiếng mà không báo xong) ⇒ tải lại 1 lần bằng địa chỉ khác, vẫn kẹt
    // thì bỏ câu này. Trước đây kẹt 1 câu ⇒ mọi câu sau cứ xếp hàng chờ ⇒ "đọc 3–4 câu rồi im luôn".
    let lastPos = -1, still = 0;
    const wd = setInterval(() => {
      if (my !== tok || a.ended) return clearInterval(wd);
      if (vid.paused) return;
      if (a.currentTime > lastPos + 0.01) { lastPos = a.currentTime; still = 0; return; }
      if ((still += 0.5) < 1.5) return;
      clearInterval(wd);
      a.onended = a.onerror = null; a.pause();
      if (v < 1 && !stale(c)) { au = null; play(c, v + 1); } else done(my);
    }, 500);
  }
  function done(my) {
    if (my !== tok) return;
    delete el.dataset.busy;
    au = null; auCue = null; loading = false;
    // câu đang chờ (tối đa 3) còn hạn ⇒ đọc nối 1 hơi
    const q = next.filter((g) => !stale(g));
    next = [];
    if (!q.length || vid.paused) { unduck(); return; }
    let n = q.shift();
    while (q.length && n.say.length + q[0].say.length < 160) { const m = q.shift(); n = { ...m, say: n.say + ' ' + m.say, startTime: n.startTime }; }
    next = q;
    play(n);
  }
  function onCue(cue) {
    if (!live(cue) && cue.startTime < doneTo - 0.05) return;
    const c = group(cue);
    if (!c.live) doneTo = c.last;
    const k = text(c).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
    if (!k || (k === said && Date.now() - saidAt < 8000)) return;
    said = k; saidAt = Date.now();
    if (loading || (au && !au.ended)) {   // đang đọc / đang tải câu trước ⇒ KHÔNG cắt: đọc nhanh lên cho xong, câu này chờ
      next.push(c);
      if (next.length > 3) next.shift();
      if (au) au.playbackRate = Math.min(subRateMax(), au.playbackRate * 1.25);
      get(text(c)).catch(() => {});
    } else play(c);
  }
  for (const track of tracks) {
    let curCue = null;
    track.addEventListener('cuechange', () => {
      if (!subTtsOn() || !subOn() || M.vid !== vid) return;
      const c = track.activeCues && track.activeCues[0];
      if (!c || c === curCue || (curCue && c.text === curCue.text && c.startTime === curCue.startTime)) return;  // nạp lại file ⇒ câu cũ
      curCue = c;
      if (vid.paused || vid.seeking || (!live(c) && c.endTime - vid.currentTime < 0.4)) return;
      onCue(c);
    });
  }
  // tải trước tiếng các câu sẽ hiện trong 10s tới (file phụ đề / dịch trước) — mỗi giây xét 1 lần
  vid.addEventListener('timeupdate', () => {
    if (!subTtsOn() || !subOn() || M.vid !== vid || Date.now() - preAt < 1000) return;
    preAt = Date.now();
    const t = vid.currentTime;
    let n = 0;
    for (const tr of tracks) for (const c of tr.cues || []) {
      if (c.startTime > t + 10) break;
      if (c.startTime >= t - 0.2 && !live(c) && n++ < 6) get(group(c).say).catch(() => {});
    }
  });
  // Chỉ dừng đọc khi người xem DỪNG / TUA THẬT: trình phát HLS tự nhảy qua chỗ hở vài phần giây (seeking nhỏ) hoặc tạm dừng
  // chốc lát khi tải (điện thoại mạng yếu) ⇒ trước đây cắt ngang câu đang đọc
  vid.addEventListener('timeupdate', () => { if (!vid.seeking) lastT = vid.currentTime; });
  vid.addEventListener('seeking', () => { if (Math.abs(vid.currentTime - lastT) > 2) { said = ''; stop(); } });
  vid.addEventListener('pause', () => setTimeout(() => { if (vid.paused && M.vid === vid) { said = ''; stop(); } }, 600));
  // trạng thái để dò lỗi (console: M.subTts.dbg())
  const dbg = () => ({ au: !!au, auT: au && +au.currentTime.toFixed(1), auP: au && au.paused, auE: au && au.ended, loading, next: next.map((g) => g.say), tok,
    cue: auCue && auCue.say, vol: +vid.volume.toFixed(2) });
  return (M.subTts = { stop, vid, dbg });
}

// Đọc file .vtt ⇒ câu (đổi từ áp lúc hiện) + NOTE live (đoạn đã có, độ dài phim). Tự đọc (không dùng <track>) ⇒ nạp lại được
// khi server dịch trước thêm đoạn mới mà không phải dựng lại track.
function mParseVtt(txt) {
  const out = { cues: [], cov: null, dur: 0 };
  const m = /^NOTE live dur=([\d.]+) cover=([\d.;-]*)/m.exec(txt);
  if (m) out.dur = +m[1], out.cov = m[2].split(';').filter(Boolean).map((x) => x.split('-').map(Number));
  const sec = (x) => x.split(':').reduce((a, b) => a * 60 + +b, 0);
  for (const blk of txt.replace(/\r/g, '').split(/\n{2,}/)) {
    const ln = blk.split('\n'), i = ln.findIndex((l) => l.includes('-->'));
    if (i < 0) continue;
    const mm = /([\d:.]+)\s*-->\s*([\d:.]+)(.*)/.exec(ln[i]), text = ln.slice(i + 1).join('\n').trim();
    if (!mm || !text) continue;
    const lp = /line:([\d.]+)%/.exec(mm[3]);
    out.cues.push({ s: sec(mm[1]), e: sec(mm[2]), line: lp ? +lp[1] : null, text });
  }
  return out;
}

// opt.ahead === false: không nhờ server dịch trước (video không có trong Media/video, vd. lướt video twitter — reels.js)
async function mLoadSub(id, vid, opt = {}) {
  // trang dựng lại 2 lần cho cùng 1 video ⇒ chỉ nạp 1 lần (2 lần ⇒ 2 track, 2 bộ đọc to ⇒ đọc lặp câu)
  if (vid._subLoad) return;
  vid._subLoad = 1;
  if (typeof sayBuild === 'function') sayBuild();
  const getVtt = async () => {
    try {
      const r = await fetch(mU(`/media/sub/${id}.vtt`), { cache: 'no-cache' });
      if (r.ok) { const t = await r.text(); if (/^WEBVTT/.test(t)) return mParseVtt(t); }
    } catch (e) {}
    return null;
  };
  let f = await getVtt();
  if (M.vid !== vid) return;
  const b = $('mSubBtn'), tracks = [];
  let live = null, note = '', ahead = '', full = false;
  // cov: đoạn đã có trong file (dịch trực tiếp đã lưu / server dịch trước) ⇒ dịch trực tiếp nhảy qua
  const cov = [];
  const covered = (t) => cov.some(([a, z]) => t >= a - 0.3 && t <= z - 0.3);
  const ft = vid.addTextTrack('subtitles', 'Tiếng Việt', 'vi');
  tracks.push(ft);
  let shown = '';
  function fill(x) {
    cov.splice(0, cov.length, ...(x && x.cov ? x.cov : []));
    // File làm sẵn (không NOTE live) hoặc phủ gần hết phim (hở ≤ 3s ở 2 đầu) ⇒ đủ, khỏi dịch
    let reach = 0;
    for (const [a, z] of cov) if (a <= reach + 1.5) reach = Math.max(reach, z);
    full = !!x && (!x.cov || (x.dur > 0 && cov.length > 0 && cov[0][0] <= 3 && reach >= x.dur - 3));
    const key = x ? x.cues.map((c) => c.s + c.text).join('|') : '';
    if (key === shown) return;
    shown = key;
    for (const c of [...(ft.cues || [])]) ft.removeCue(c);
    for (const c of x ? x.cues : []) {
      const q = new VTTCue(c.s, c.e, c.text.split('\n').map(subFix).join('\n'));
      subPlace(q, c.line);
      ft.addCue(q);
    }
  }
  fill(f);
  if (!full) {
    // Server không có Lens (chưa cài chrome-lens-py) ⇒ không có dịch trực tiếp
    if (M.lensOk === undefined) {
      try { M.lensOk = !!(await (await fetch(mU('/media/lens/ok'), { cache: 'no-store' })).json()).ok; } catch (e) { M.lensOk = false; }
    }
    if (M.vid !== vid) return;
    if (M.lensOk && opt.lens !== false) {   // lens:false ⇒ phim JAV: phụ đề subtitlecat làm trước (jav_sub.py), không đọc hình
      const lt = vid.addTextTrack('subtitles', 'Tiếng Việt (trực tiếp)', 'vi');
      tracks.push(lt);
      live = mLiveSub(vid, lt, id, covered, (s) => { note = s; sync(); }, () => startAhead());
    }
    // Đọc trước trên máy xem (mAheadSub): server không tự đọc trước được (điện thoại) + phim đã thấy có phụ đề
    let srvAhead = null, seen = !!(f && f.cues.length), mine = null;
    const startAhead = () => {
      seen = true;
      if (srvAhead !== false || !M.lensOk || opt.lens === false || full || M.vid !== vid) return;
      mine ||= mAheadSub(vid, id, covered, (list, cv) => {
        cov.push(cv);
        for (const s of list) {
          const q = new VTTCue(s.start, s.end, subFix(s.vi));
          subPlace(q, s.y != null ? s.y * 100 : null);
          ft.addCue(q);
        }
      }, (s) => { ahead = s; sync(); });
      M.subAhead = mine;
      mine.go();
    };
    // Dịch trước (sub_ahead.py trên PC): cứ ~3s báo chỗ đang xem; file đổi ⇒ nạp lại câu. Server không làm được ⇒ thôi hỏi.
    let made = -1, busyA = false;
    const tick = async () => {
      if (M.vid !== vid) { clearInterval(iv); vid.removeEventListener('seeked', tick); return; }
      if (busyA || full || !subOn() || (vid.paused && made >= 0)) return;
      busyA = true;
      try {
        const j = await (await fetch(mU(`/media/sub/ahead/${id}?t=${vid.currentTime.toFixed(1)}`), { cache: 'no-store' })).json();
        if (!j.ok) { clearInterval(iv); vid.removeEventListener('seeked', tick); ahead = j.none ? 'phim này không có' : ''; srvAhead = false;
          // server vừa làm xong giữa 2 lần hỏi (phụ đề JAV dịch cả phim trong vài giây) ⇒ nạp nốt file rồi mới thôi
          const x = await getVtt(); if (M.vid !== vid) return; if (x) fill(x);
          if (seen) startAhead(); sync(); return; }
        srvAhead = true;
        ahead = j.find ? 'đang tìm…' : j.err ? '' : 'trước ' + mDur(j.pos);   // find: phim JAV chưa có câu nào
        if (j.made !== made) {
          made = j.made;
          const x = await getVtt();
          if (M.vid === vid && x) fill(x);
        }
        sync();
      } catch (e) {} finally { busyA = false; }
    };
    let iv = 0;
    if (opt.ahead !== false) {
      iv = setInterval(tick, 3000);
      vid.addEventListener('seeked', tick);
      tick();
    }
  }
  function sync() {
    for (const t of tracks) t.mode = subOn() ? 'showing' : 'hidden';
    const st = full ? '' : ahead || note;
    // nút gọn (điện thoại hẹp): "CC Việt" + trạng thái chữ nhỏ; bật ⇒ viền màu nhấn. Chi tiết để ở title (giữ chuột)
    b.innerHTML = `${icon('captions')}<span>Việt</span>${st && subOn() ? `<small class="msub-st">${esc(st)}</small>` : ''}`;
    b.classList.toggle('on', subOn());
    b.setAttribute('aria-pressed', subOn());
    b.title = (subOn() ? 'Phụ đề Việt: BẬT. ' : 'Phụ đề Việt: tắt. ') + (full ? 'Phụ đề đã có đủ' : 'Máy chủ đọc trước đoạn sắp xem (khớp giờ); chỗ chưa kịp thì đọc chữ trên hình bằng Google Lens (trễ ~1s). '
      + 'Câu đã dịch được LƯU LẠI ⇒ lần sau hiện ngay.');
  }
  b.hidden = false;
  b.onclick = () => { localStorage.setItem('m-sub', subOn() ? '0' : '1'); sync(); };
  // ▲ ▼: mỗi lần 3% chiều cao; câu đang hiện dời ngay (gỡ ra gắn lại cho trình duyệt vẽ lại)
  const move = (d) => {
    const v = Math.max(-60, Math.min(15, subDy() + d));
    localStorage.setItem('m-suby', String(v));
    for (const t of tracks) for (const q of [...(t.cues || [])]) {
      q.line = Math.max(0, Math.min(92, (q._base ?? 88) + v));
      if (t.activeCues && [...t.activeCues].includes(q)) { t.removeCue(q); t.addCue(q); }
    }
  };
  const up = $('mSubUp'), dn = $('mSubDn');
  if (up && dn) {   // màn lướt video (reels.js) không có ▲ ▼
    up.hidden = dn.hidden = false;
    up.onclick = () => move(-3);
    dn.onclick = () => move(3);
  }
  const tts = mSubTts(vid, tracks), bt = $('mSubTts');
  const syncT = () => {
    bt.setAttribute('aria-pressed', subTtsOn());
    bt.classList.toggle('on', subTtsOn());
    bt.title = 'Đọc to phụ đề bằng giọng Google: ' + (subTtsOn() ? 'BẬT' : 'tắt');
  };
  bt.hidden = false;
  bt.onclick = () => { localStorage.setItem('m-subtts', subTtsOn() ? '0' : '1'); if (!subTtsOn()) tts.stop(); syncT(); };
  syncT();
  sync();
}

// Chụp dải phụ đề của 1 video ⇒ { mask: bản đồ điểm chữ trắng (lấy thưa 1/4), n: số điểm sáng }. Khung bị chặn đọc ⇒ ném lỗi.
function mSubGrab(v, cv, cx) {
  const W = v.videoWidth, H = v.videoHeight, sx = W * SUB_X0, sw = W * (SUB_X1 - SUB_X0), sy = H * SUB_Y0, sh = H - sy;
  cv.width = SUB_W; cv.height = Math.round(SUB_W * sh / sw);
  cx.drawImage(v, sx, sy, sw, sh, 0, 0, cv.width, cv.height);
  const px = cx.getImageData(0, 0, cv.width, cv.height).data;
  const mask = new Uint8Array(Math.ceil(cv.width / 4) * Math.ceil(cv.height / 4));
  let n = 0, k = 0;
  for (let y = 0; y < cv.height; y += 4) for (let x = 0; x < cv.width; x += 4, k++) {
    const i = (y * cv.width + x) * 4;
    if (px[i] > 200 && px[i + 1] > 200 && px[i + 2] > 200) { mask[k] = 1; n++; }
  }
  return { mask, n };
}
function mSubSame(a, b) {
  let d = 0;
  for (let i = 0; i < a.length; i++) d += a[i] ^ b[i];
  return d <= Math.max(20, a.length * 0.002);
}
async function mSubLens(cv, id = '') {
  const blob = await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.8));
  // text/plain ⇒ request "đơn giản", không preflight CORS (server khác cổng / tunnel)
  // ?v=<id phim>: server nhớ chữ đứng yên suốt phim (logo chìm) theo từng phim ⇒ tự bỏ (sub_wm.Static)
  const r = await fetch(mU('/media/lens/sub' + (id ? '?v=' + encodeURIComponent(id) : '')), { method: 'POST', body: new Blob([blob], { type: 'text/plain' }) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || 'HTTP ' + r.status);
  return j;
}

// ---- Đọc trước phụ đề NGAY TRÊN MÁY ĐANG XEM (2026-12-16) ----
// Server là điện thoại A10: RAM trống ~300 MB, chạy ffmpeg là Android tắt luôn server ⇒ máy xem tự lo: mở ngầm bản thứ 2 của phim
// (tắt tiếng, 2 điểm ảnh, mức hình thấp) chạy TRƯỚC chỗ đang xem, chụp chữ ⇒ Lens ⇒ gom ~8 câu dịch 1 lần theo ngữ cảnh
// (/media/sub/ctx) ⇒ câu + giọng đọc có sẵn trước khi xem tới. Đoạn chưa kịp / máy không cho chạy ngầm ⇒ dịch trực tiếp như cũ.
// - phim chính sắp hết đệm ⇒ bản ngầm nhường mạng; chỉ chạy trước AH_MAX giây rồi nghỉ, còn < AH_MIN mới chạy tiếp
// - chỉ bật khi phim thật sự CÓ phụ đề cứng (go() gọi khi đã có ít nhất 1 câu) ⇒ phim không chữ khỏi tốn gấp đôi dung lượng
const AH_LEAD = 3, AH_MAX = 60, AH_MIN = 30, AH_TICK = 150, AH_RATE = 2, AH_LENS = 3;
function mAheadSub(vid, id, covered, add, status) {
  let av = null, hls = null, timer = 0, dead = false, fails = 0;
  let last = null, inflight = 0, chain = Promise.resolve(), gen = 0, moveAt = 0, lastPos = -1;
  let cur = null, segs = [], prev = [], a = 0, edge = true, seeking = false;   // a: đầu đoạn chưa gửi; edge: câu đầu bị cắt ngang
  const cv = document.createElement('canvas'), cx = cv.getContext('2d', { willReadFrequently: true });
  const nk = (s) => (s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
  // 2 lần đọc cùng 1 câu hay lệch 1–2 chữ ⇒ so theo cặp chữ liền nhau
  const alike = (x, y) => {
    x = nk(x); y = nk(y);
    if (!x || !y) return false;
    if (x === y) return true;
    if (Math.min(x.length, y.length) < 4) return false;
    const g = (s) => { const o = new Set(); for (let i = 0; i < s.length - 1; i++) o.add(s.slice(i, i + 2)); return o; };
    const p = g(x), q = g(y);
    let n = 0;
    for (const k of p) if (q.has(k)) n++;
    return 2 * n / (p.size + q.size) >= 0.7;
  };
  function kill() {
    clearInterval(timer); timer = 0; gen++;
    if (hls) { hls.destroy(); hls = null; }
    if (av) { av.pause(); av.removeAttribute('src'); av.load(); av.remove(); av = null; }
  }
  function fail(why) {   // thử lại 1 lần, vẫn hỏng ⇒ thôi, để dịch trực tiếp lo
    kill();
    if (++fails > 1 || M.vid !== vid) { dead = true; status(''); console.warn('[đọc trước phụ đề] dừng:', why); return; }
    setTimeout(() => { if (M.vid === vid) open(); }, 4000);
  }
  // giây đầu tiên ≥ t chưa có phụ đề
  const gap = (t) => { while (t < vid.duration && covered(t + 0.3)) t += 0.5; return t; };
  function jump(t) {
    gen++;
    last = null; cur = null; segs = []; prev = []; a = t; edge = true; seeking = true; moveAt = Date.now(); lastPos = -1;
    chain = Promise.resolve();
    av.currentTime = t;
  }
  // Chốt các câu đã xong [a, b] ⇒ dịch theo ngữ cảnh ⇒ đưa lên màn + lưu server
  function commit(b) {
    if (b - a < 0.3) return;
    const list = segs, from = a, ctx = prev.slice(-6), my = gen;
    segs = []; a = b; prev = [...prev, ...list].slice(-8);
    const slim = (x) => ({ zh: x.zh, en: x.en });
    (async () => {
      if (list.length) {
        try {
          const r = await fetch(mU('/media/sub/ctx'), { method: 'POST', body: new Blob([JSON.stringify({ lines: list.map(slim), prev: ctx.map(slim) })], { type: 'text/plain' }) });
          const j = await r.json();
          if (r.ok && j.vi && j.vi.length === list.length) list.forEach((s, i) => { s.vi = j.vi[i] || s.vi; });
        } catch (e) {}   // lỗi ⇒ giữ bản dịch rời của Lens
      }
      const ok = list.filter((s) => s.vi);
      fetch(mU(`/media/sub/live/${id}`), { method: 'POST', body: new Blob([JSON.stringify({ segs: ok, cover: [[from, b]], dur: vid.duration || 0 })], { type: 'text/plain' }), keepalive: true }).catch(() => {});
      if (M.vid === vid && !dead) { add(ok, [from, b]); if (my === gen) status('trước ' + mDur(b)); }
    })();
  }
  const close = (t) => {
    if (cur) {
      // câu đầu tiên sau khi nhảy tới: chữ có sẵn từ trước ⇒ không biết lúc bắt đầu ⇒ để dịch trực tiếp lo, đoạn tính từ cuối câu đó
      if (cur.cut) a = t; else if (t - cur.start >= 0.3 && cur.vi) segs.push({ ...cur, end: t });
    }
    cur = null;
  };
  // kết quả Lens xử lý ĐÚNG THỨ TỰ khung hình (ảnh sau về trước thì chờ)
  function onText(t, j, first) {
    const s = j && (j.zh || j.en);
    if (!s || !j.vi) { close(t); return; }
    if (cur && (alike(cur.zh || cur.en, s) || j.vi === cur.vi)) return;
    close(t);
    if (segs.length) {   // hết câu ⇒ đủ 8 câu, hoặc câu đầu sắp tới lượt hiện ⇒ gửi dịch
      const wait = segs[0].start - vid.currentTime;
      if (segs.length >= 8 || wait < 8) commit(t);
    }
    cur = { start: t, zh: j.zh, en: j.en, vi: j.vi, y: j.y != null ? Math.max(0, SUB_Y0 + j.y * (1 - SUB_Y0) - 0.01) : null, cut: first };
  }
  function tick() {
    if (M.vid !== vid) { kill(); dead = true; return; }
    if (!av) return;
    const now = vid.currentTime, t = av.currentTime;
    if (!subOn()) { hold(true); return; }
    // phim chính đang tua / đang chờ tải ⇒ bản ngầm ngừng tải hẳn, nhường hết mạng (trình duyệt chỉ mở 6 đường tới server)
    if (vid.seeking || (vid.readyState < 3 && !vid.ended)) { hold(true); moveAt = Date.now(); return; }
    if (av.readyState < 1) { hold(false); if (Date.now() - moveAt > 30e3 && av.readyState < 1) fail('không mở được video'); return; }
    if (seeking) {
      hold(false);
      if (av.seeking || av.readyState < 2) { if (Date.now() - moveAt > 20e3) fail('tua quá lâu'); return; }
      seeking = false;
    }
    // người xem tua đi chỗ khác / đã vượt bản ngầm / tới đoạn đã có ⇒ nhảy tới chỗ trống kế tiếp
    if (t < now + 0.5 || t > now + AH_MAX + 20) {
      const g = gap(now + AH_LEAD);
      if (g < (vid.duration || 0) - 2 && g < now + AH_MAX && Math.abs(g - t) > 1) { flushNow(t); jump(g); return; }
      if (g >= now + AH_MAX) { av.pause(); return; }
    } else if (covered(t + 0.3) && t > a + 0.5) {
      const g = gap(t);
      if (g >= (vid.duration || 0) - 2) { flushNow(t); av.pause(); return; }
      if (g - t > 1) { flushNow(t); jump(g); return; }
    }
    // nhường mạng cho phim chính: đệm còn < 6s mà chưa tải xong phim ⇒ dừng bản ngầm
    let buf = 0;
    for (let i = 0; i < vid.buffered.length; i++) if (vid.buffered.start(i) <= now + 0.3 && vid.buffered.end(i) > now) buf = vid.buffered.end(i) - now;
    const poor = buf < 6 && now + buf < (vid.duration || 0) - 1;
    const lead = t - now;
    if (poor || inflight >= AH_LENS || lead > AH_MAX || av.ended) {
      if (poor) hold(true); else if (!av.paused) av.pause();
      if (av.ended || lead > AH_MAX) flushWhenIdle(t);
      moveAt = Date.now();
      if (av.ended || lead > AH_MAX) { rest = true; return; }
    } else if (av.paused && (!rest || lead < AH_MIN)) {
      rest = false; moveAt = Date.now(); hold(false);
      av.play().catch((e) => { if (e && e.name === 'NotAllowedError') { dead = true; kill(); status(''); } });
    }
    // câu chờ dịch mà sắp tới lượt hiện ⇒ gửi luôn, khỏi đợi đủ 8 câu
    if (segs.length && !cur && segs[0].start - now < 8) { const my = gen; chain = chain.then(() => { if (my === gen && !cur && segs.length) commit(segs[segs.length - 1].end); }); }
    if (av.paused) return;
    if (t === lastPos) { if (Date.now() - moveAt > 20e3) fail('đứng hình'); return; }
    lastPos = t; moveAt = Date.now();
    let g;
    try { g = mSubGrab(av, cv, cx); } catch (e) { dead = true; kill(); status(''); return; }
    const first = edge, my = gen;
    edge = false;
    if (g.n < 15) {   // không có chữ ⇒ hết câu
      if (last && last !== 1) chain = chain.then(() => { if (my === gen) close(t); });
      last = 1; return;
    }
    if (last && last !== 1 && mSubSame(g.mask, last)) return;
    last = g.mask;
    inflight++;
    const p = mSubLens(cv, id).catch(() => null).finally(() => { inflight--; });
    chain = chain.then(() => p).then((j) => {
      if (my !== gen) return;
      if (!j) { flushNow(t); a = t; cur = null; return; }   // Lens lỗi ⇒ đoạn này không tính là đã có
      onText(t, j, first);
    });
  }
  let rest = false, held = false;
  function hold(on) {
    if (on && !av.paused) av.pause();
    if (!hls || !hls.levels.length || held === on) return;   // chưa có danh sách đoạn phim mà ngừng ⇒ không bao giờ tải lại
    held = on;
    if (on) hls.stopLoad(); else hls.startLoad();
  }
  function flushNow() { if (segs.length) commit(segs[segs.length - 1].end); }
  // đã chạy trước đủ xa ⇒ đợi Lens trả hết rồi chốt luôn phần đã đọc
  let idleGen = -1;
  function flushWhenIdle(t) {
    if (inflight || idleGen === gen + t) return;
    idleGen = gen + t;
    const my = gen;
    chain = chain.then(() => { if (my === gen) commit(cur ? cur.start : t); });
  }
  function open() {
    if (dead || av || M.vid !== vid || !M.hp) return;
    const o = M.hp.o;
    av = document.createElement('video');
    av.muted = av.defaultMuted = true; av.playsInline = true; av.preload = 'auto';
    av.setAttribute('muted', ''); av.setAttribute('playsinline', ''); av.setAttribute('aria-hidden', 'true');
    av.disablePictureInPicture = true; av.disableRemotePlayback = true;
    if (vid.crossOrigin != null) av.crossOrigin = vid.crossOrigin;
    // vẫn phải "nhìn thấy" (không display:none) thì iPhone mới giải mã khung hình
    av.style.cssText = 'position:fixed;left:0;bottom:0;width:2px;height:2px;opacity:.01;pointer-events:none;z-index:-1';
    document.body.appendChild(av);
    av.defaultPlaybackRate = av.playbackRate = AH_RATE;
    const at = gap(vid.currentTime + AH_LEAD);
    held = false;
    if (o.kind === 'hls' && window.Hls && Hls.isSupported()) {
      hls = new Hls({ maxBufferLength: 12, maxMaxBufferLength: 20, backBufferLength: 0, startPosition: at, fLoader: M.hp.pngStripLoader() });
      // mức hình nhỏ nhất mà chữ vẫn đọc được (≥ 480p) ⇒ nhẹ mạng
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        M.hp.oneCodec(hls);
        const ls = hls.levels.map((l, i) => [l.height || 0, i]).filter((x) => x[0] >= 480).sort((x, y) => x[0] - y[0]);
        if (ls.length) hls.currentLevel = hls.startLevel = ls[0][1];
      });
      hls.on(Hls.Events.ERROR, (_, d) => { if (d.fatal) fail(d.details); });
      hls.loadSource(/\/m\?s=/.test(o.src) ? o.src + '&d=1' : o.src);
      hls.attachMedia(av);
    } else {
      av.addEventListener('error', () => { if (av) fail('lỗi tải'); });
      av.src = o.src;
    }
    const me = av;
    av.addEventListener('loadedmetadata', () => { if (av === me) { av.playbackRate = AH_RATE; jump(at); } }, { once: true });
    moveAt = Date.now();
    timer = setInterval(tick, AH_TICK);
  }
  // Tắt riêng trên 1 máy để dò lỗi: localStorage 'm-ahead' = '0'
  return { go: () => { if (localStorage.getItem('m-ahead') !== '0' && !timer && !dead && !av) open(); }, dbg: () => ({ dead, fails, t: av && +av.currentTime.toFixed(1), paused: av && av.paused, inflight, wait: segs.length, a }) };
}

// covered(t): đoạn đã có trong file lưu ⇒ không chụp (file track lo); null = chụp cả phim.
// Câu hiện xong ⇒ ghi vào `saved` + đoạn đã chạy dịch liên tục ⇒ gửi /media/sub/live/<id> mỗi 20s, khi dừng, khi rời trang.
function mLiveSub(vid, track, id, covered, status, onText) {
  if (vid._liveSub) return vid._liveSub;   // trang dựng lại 2 lần ⇒ chỉ 1 vòng chụp cho mỗi video
  const cv = document.createElement('canvas'), cx = cv.getContext('2d', { willReadFrequently: true });
  let last = null, busy = 0, seq = 0, shownSeq = 0, cue = null, lastZh = '', dead = false;
  let rec = null, cov = null, lastT = 0, errUntil = 0;   // câu đang hiện (chưa xong) / đoạn đang chạy dịch liên tục
  const saved = [], covs = [];
  const done = (end) => {
    if (rec && end - rec.start >= 0.3) saved.push({ ...rec, end });
    rec = null;
  };
  const closeCov = () => { if (cov && cov[1] - cov[0] >= 1) covs.push(cov); cov = null; };
  function flush(beacon) {
    if (cov) { closeCov(); cov = [lastT, lastT]; }
    if (!saved.length && !covs.length) return;
    const body = JSON.stringify({ segs: saved.splice(0), cover: covs.splice(0), dur: vid.duration || 0 });
    const url = mU(`/media/sub/live/${id}`), blob = new Blob([body], { type: 'text/plain' });
    if (beacon && navigator.sendBeacon) navigator.sendBeacon(url, blob);
    else fetch(url, { method: 'POST', body: blob, keepalive: true }).catch(() => {});
  }
  // Gỡ câu đang hiện / nằm sau chỗ đang xem (Chrome không cập nhật câu đang hiện khi chỉ sửa endTime) ⇒ không chồng câu
  const endCue = (at = vid.currentTime) => {
    done(at);
    for (const c of [...(track.cues || [])]) if (c.endTime > vid.currentTime) track.removeCue(c);
    cue = null; lastZh = '';
  };
  // Tua ⇒ chốt câu + đoạn đang dịch (tới chỗ trước khi tua), bỏ câu đang hiện
  vid.addEventListener('seeking', () => {
    done(lastT); closeCov();
    for (const c of [...(track.cues || [])]) track.removeCue(c);
    cue = null; lastZh = ''; last = null;
  });
  vid.addEventListener('pause', () => flush());
  const onHide = () => { if (M.vid === vid) { done(vid.currentTime); flush(true); } };
  addEventListener('pagehide', onHide);
  const flushIv = setInterval(() => flush(), 20e3);
  const timer = setInterval(async () => {
    if (M.vid !== vid) {   // sang phim khác ⇒ gửi nốt rồi thôi
      clearInterval(timer); clearInterval(flushIv); removeEventListener('pagehide', onHide);
      done(lastT); flush();
      return;
    }
    if (dead || vid.paused || vid.seeking || !subOn() || !vid.videoWidth) return;
    const t = vid.currentTime;
    if (covered && covered(t)) {   // đoạn đã lưu ⇒ file track hiện, khỏi chụp
      if (cue || rec) endCue(t);
      closeCov(); lastT = t;
      return;
    }
    // đoạn đang dịch liên tục: tính cả lúc đang chờ Lens (busy); Lens lỗi ⇒ đoạn đó không tính là đã có
    if (!errUntil || Date.now() > errUntil) {
      if (cov && t >= cov[1] - 0.1 && t - cov[1] < 4) cov[1] = t; else { closeCov(); cov = [t, t]; }
    } else closeCov();
    lastT = t;
    if (busy >= SUB_PAR) return;
    let g;
    try { g = mSubGrab(vid, cv, cx); } catch (e) { dead = true; status('nguồn này chặn đọc khung hình'); return; }
    if (g.n < 15) { if (cue || rec) endCue(); last = g.mask; return; }   // không có chữ
    if (last && mSubSame(g.mask, last)) return;   // giống khung trước ⇒ câu chưa đổi, khỏi gửi
    last = g.mask;
    busy++;
    const t0 = vid.currentTime, my = ++seq;
    try {
      const j = await mSubLens(cv, id);
      status('');
      if (M.vid !== vid || vid.seeking || Math.abs(vid.currentTime - t0) > 8) return;  // đã tua đi chỗ khác
      if (my < shownSeq || (covered && covered(vid.currentTime))) return;   // ảnh chụp sau đã về trước / file đã có đoạn này
      shownSeq = my;
      if (j.zh && j.zh === lastZh && cue) return;     // vẫn câu cũ (nền đổi chứ chữ không đổi)
      if (cue && rec && j.vi && j.vi === rec.vi) return;   // Lens đọc lệch chữ Trung nhưng dịch ra y câu cũ ⇒ giữ câu cũ
      endCue(t0);
      if (!j.vi) return;
      lastZh = j.zh || j.en;
      // câu bắt đầu từ lúc CHỤP (không phải lúc Lens trả) ⇒ bản lưu khớp giờ hơn
      const now = Math.min(t0, vid.currentTime), line = j.y != null ? Math.max(0, SUB_Y0 + j.y * (1 - SUB_Y0) - 0.01) : null;
      cue = new VTTCue(now, now + 30, subFix(j.vi));   // hết câu ⇒ endCue gỡ
      subPlace(cue, line != null ? line * 100 : null);
      track.addCue(cue);
      if (onText) onText();   // phim có phụ đề cứng thật ⇒ bật đọc trước
      rec = { start: now, zh: j.zh, en: j.en, vi: j.vi, y: line };   // lưu bản Việt GỐC (đổi từ áp lúc hiện)
    } catch (e) {
      status('Lens lỗi, thử lại…');
      last = null; errUntil = Date.now() + 4000; closeCov();
      await new Promise((r) => setTimeout(r, 3000));
    } finally { busy--; }
  }, SUB_TICK);
  return (vid._liveSub = { stop: () => { clearInterval(timer); clearInterval(flushIv); } });
}

async function mResolve(v) {
  const r = await fetch(mU(`/media/resolve/${v.id}`));
  if (!r.ok) return null;
  const j = await r.json();
  if (!j.media) return null;
  v.media = j.media; v.kind = j.kind || v.kind;
  return { src: mP(v.src, v.media), kind: v.kind };
}

// javcc: khung ẩn /media/frame?x=1 giải mã link m3u8 ngay trên máy xem ⇒ {lcsrc}. Nhớ 20 phút (fresh ⇒ hỏi lại). Chờ trang
// tối đa 75s (nguồn có lúc 36s mới trả; server chờ 10 + 60s), trang về rồi mà 15s không có link ⇒ null (trang nguồn đổi cách giải mã / mạng lỗi) ⇒ trang xem dùng khung trình phát của họ.
const mFrameCache = new Map();
function mFrameSrc(v, tk, fresh) {
  const hit = mFrameCache.get(v.id);
  if (hit && !fresh && Date.now() - hit.at < 20 * 60e3) return Promise.resolve(hit.u);
  return new Promise((ok) => {
    const f = document.createElement('iframe');
    f.className = 'mframe-res';
    f.setAttribute('sandbox', 'allow-scripts');
    f.setAttribute('aria-hidden', 'true');
    f.style.cssText = 'position:absolute;width:1px;height:1px;left:-9999px;top:0;border:0;opacity:0';
    let done = false;
    const end = (u) => {
      if (done) return;
      done = true;
      removeEventListener('message', on);
      clearTimeout(tm);
      f.remove();
      if (u) mFrameCache.set(v.id, { u, at: Date.now() });
      ok(u);
    };
    const on = (e) => {
      if (e.source === f.contentWindow && e.data && typeof e.data.lcsrc === 'string' && /^https?:\/\//.test(e.data.lcsrc)) end(e.data.lcsrc);
    };
    let tm = setTimeout(() => end(null), 75000);
    f.onload = () => { if (done) return; clearTimeout(tm); tm = setTimeout(() => end(null), 15000); };
    addEventListener('message', on);
    f.src = `${MAPI}/media/frame?x=1&t=${encodeURIComponent(tk)}&u=${encodeURIComponent(v.frame)}`;
    document.body.appendChild(f);
  });
}
// Khung trình phát của họ (dự phòng): c=<mã phim> đầu query ⇒ SubViet trong khung tìm mã ở địa chỉ khung trước tiên
function mFrameShow(box, v, tk, code) {
  if (!box || !box.isConnected) return;
  const src = `${MAPI}/media/frame?${code ? `c=${encodeURIComponent(code)}&` : ''}t=${encodeURIComponent(tk)}&u=${encodeURIComponent(v.frame)}`;
  box.innerHTML = `<iframe class="mframe" data-code="${esc(code)}" src="${esc(src)}" sandbox="allow-scripts allow-forms" allow="autoplay; fullscreen; encrypted-media" allowfullscreen></iframe>`;
}

// hls.js (400KB) chỉ nạp khi mở video HLS lần đầu — trang truyện / GitHub Pages không phải tải; nạp lỗi ⇒ vplayer dùng HLS gốc
let mHlsP = null;
function mNeedHls() {
  if (window.Hls) return Promise.resolve(); // nạp cả khi có HLS gốc: hls.js mới chọn được độ phân giải
  return (mHlsP ||= new Promise((ok) => { const s = document.createElement('script'); s.src = 'vendor/hls.min.js'; s.onload = s.onerror = ok; document.head.appendChild(s); }));
}
// Chỉ lưu khi vị trí THẬT SỰ đổi so với lần lưu / lần nhảy tới gần nhất (vidSaved): trang mở sẵn đang dừng ở chỗ cũ mà ghi lại lúc thoát
// ⇒ mang giờ mới, đè mất vị trí mới của máy khác (2026-12-23)
function mSavePlayer() {
  if (!M.vid || !M.vidId || !(M.vid.currentTime > 0)) return;
  const t = M.vid.currentTime;
  if (M.vidSaved != null && Math.abs(t - M.vidSaved) < 1) return;
  M.vidSaved = t; M.vidMoved = true;
  mSave(M.vidId, t, M.vid.duration || M.data.video.byId.get(M.vidId)?.dur);
}
function mResumeAt(pos) {
  M.vidSaved = pos;
  M.vid.currentTime = pos;
  const note = $('mResumeNote');
  if (!note) return;
  note.innerHTML = `${icon('play', 'fill sm')} Đang xem tiếp từ ${mDur(pos)}`;
  note.hidden = false;
}
// Lịch sử máy khác vừa về ⇒ video đang dừng (hoặc vừa mở, chưa xem thêm) nhảy tới chỗ mới. Đang xem ⇒ máy này là bản mới nhất
addEventListener('histchange', () => {
  const vid = M.vid, h = vid && mH(M.vidId);
  if (!h || vid.readyState < 1 || (!vid.paused && M.vidMoved)) return;
  if (Math.abs(vid.currentTime - (M.vidSaved || 0)) >= 5 || Math.abs(h.pos - vid.currentTime) < 5) return;
  if (mPartial(h) && h.pos < vid.duration - 10) mResumeAt(h.pos);
});
document.addEventListener('visibilitychange', () => { if (document.hidden) mSavePlayer(); });
function mDestroyPlayer() {
  mSavePlayer();
  if (M.hp) { M.hp.destroy(); M.hp = null; }
  M.vid = null; M.vidId = null;
}
addEventListener('pagehide', mSavePlayer);

// Khung chi tiết gọn kiểu trang hentaivs (anh Thai 2026-12-07): "6,4 Tr lượt xem • Cập nhật 4 năm trước", mô tả 3 dòng +
// "Xem thêm" (mở ra: bộ, tên khác, tags, loại phim / kiểm duyệt / năm, hãng phim, trang nguồn), Thể loại = chip nhỏ luôn hiện
const mCompact = (n) => n >= 1e6 ? (n / 1e6).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' Tr' : n >= 1e3 ? Math.round(n / 1e3) + ' N' : String(n);
function mAgo(sec) {
  const d = Math.max(0, Date.now() / 1000 - sec);
  for (const [u, l] of [[31536000, 'năm'], [2592000, 'tháng'], [86400, 'ngày'], [3600, 'giờ'], [60, 'phút']]) if (d >= u) return `${Math.floor(d / u)} ${l} trước`;
  return 'vừa xong';
}
// Diễn viên như trang gốc javhdnow: thẻ ảnh nhỏ + tên; bấm ⇒ mở thư mục của người đó, y như link "Nguồn" (anh Thai 2026-12-28).
// Người không có thư mục riêng (diễn viên phụ) ⇒ tìm theo tên. Ảnh: icons/jav trước, rồi jav_idols.json {tên: số ảnh trên trang gốc}
// (src_javhdnow.py idols), không có ⇒ biểu tượng.
let mIdols = null;
function mActsHtml(v) {
  return v.authors.map((x) => {
    const p = `${SRC_NAME[v.src]}/${x}`, n = mIdols?.[x];
    const img = mAvatar(p) || (n ? mPT('javhdnow', `https://cdn.javhdnow.net/image/idol/${n}/idol-${n}.webp`) : '');
    const href = M.data.video?.tree.get(p) ? mFolderLink('video', p) : '#/video?' + new URLSearchParams({ f: SRC_NAME[v.src], q: x });
    return `<a class="vc-act" href="${esc(href)}"><span class="vc-av">${icon('user')}${img ? `<img src="${esc(img)}" alt="" loading="lazy" onerror="this.remove()">` : ''}</span><span>${esc(x)}</span></a>`;
  }).join('');
}
// Vẽ lại ô diễn viên khi bảng ảnh / danh sách phim (biết ai có thư mục) về sau trang
function mActsFill(v) { const b = $('mActs'); if (b && b.closest('#mVCard')) b.innerHTML = mActsHtml(v); }
function mActsLoad(v, id) {
  if (mIdols || !$('mActs')) return;
  fetch('jav_idols.json').then((r) => r.json()).then((d) => { mIdols = d; if (location.hash.startsWith('#/video/watch/' + id)) mActsFill(v); }).catch(() => {});
}
function mWatchCard(v) {
  const src = v.f.split('/')[0], L = (o) => esc('#/video?' + new URLSearchParams({ f: src, ...o }));
  const top = [v.views ? `${mCompact(v.views)} lượt xem` : '', v.likes ? `${mCompact(v.likes)} lượt thích` : '', v.yr ? (v.year ? `Năm ${v.year}` : '') : (v.upd || v.at) ? `Cập nhật ${mAgo(v.upd || v.at)}` : '', v.dur ? mDur(v.dur) : '']
    .filter(Boolean).join(' • ');
  const links = (arr) => [].concat(arr || []).map((x) => `<a href="${L({ q: x })}">${esc(capName(x))}</a>`).join('');
  const field = (label, body) => body ? `<div class="vc-f"><div class="vc-h">${label}</div><div class="vc-v">${body}</div></div>` : '';
  const grid = [['vtype', 'Loại phim'], ['censor', 'Kiểm duyệt'], ['year', 'Năm phát hành']].filter(([k]) => v[k] != null && v[k] !== '')
    .map(([k, l]) => field(l, `<a href="${L({ [k]: v[k] })}">${esc(v[k])}</a>`)).join('');
  const more = (v.series && !v._ser ? field('Xem trọn bộ', `<a href="${L({ q: v.series, sort: 'name' })}">${esc(v.series)}</a>`) : '')
    + field('Tên khác', (v.alt || []).map(esc).join(' · '))
    + field('Tags', links(v.keywords))
    + (grid ? `<div class="vc-grid">${grid}</div>` : '')
    + field('Diễn viên', M_JAV_SRC.has(v.src) && v.authors?.length ? `<div class="vc-acts" id="mActs">${mActsHtml(v)}</div>` : '')
    + field('Hãng phim', links(v.studio))
    // Tên gốc tiếng Trung (anh Thai 2026-12-11: để tìm sub) — phim nhiều tập bỏ đuôi "第N集"
    + field('Tên gốc', v.orig ? esc(v.drama ? v.orig.replace(/\s*第\s*\d+\s*[集话話]\s*$/, '') : v.orig) : '')
    + field('Nguồn', `<a href="${esc(mFolderLink('video', v.f))}">${esc(mLast(v.f))}</a>${v.page ? ` · <a href="${esc(v.page)}" target="_blank" rel="noopener noreferrer">Trang nguồn ${icon('globe', 'sm')}</a>` : ''}`);
  const tags = v.tags && v.tags.length ? `<div class="vc-h">Thể loại</div><div class="vc-chips">${v.tags.map((x) => `<a href="${L({ g: x })}">${esc(x)}</a>`).join('')}</div>` : '';
  // Mặc định mở sẵn phần "Xem thêm" (anh Thai chốt 2026-12-10)
  return `<div class="vcard open" id="mVCard">
    ${top ? `<div class="vc-top">${top}</div>` : ''}
    ${v.desc ? `<div class="vc-desc">${esc(v.desc)}</div>` : ''}
    <div class="vc-more">${more}</div>
    <button class="vc-tog" id="mVTog" type="button">Thu gọn</button>
    ${tags ? `<div class="vc-tags">${tags}</div>` : ''}
  </div>`;
}
function mComments(v) {
  const cmts = v.comments;
  if (!cmts || !cmts.length) return '';
  // Mặc định thu gọn, bấm tiêu đề để mở (anh Thai 2026-12-11)
  return `<details class="vcmt"><summary><h3>${icon('chat', 'sm')} ${cmts.length} bình luận</h3></summary><ul>${cmts.map((c) =>
    `<li><b>${esc(c.author)}</b>${c.time ? ` <span class="vcmt-t">${esc(c.time)}</span>` : ''}<p>${esc(c.text)}</p></li>`).join('')}</ul></details>`;
}
// Mở thẳng trang xem khi CHƯA có danh sách (mở link / tải lại trang): danh sách video vài MB, qua Wi-Fi điện thoại
// mất 10–20s (đo 2026-12-12) ⇒ lấy riêng phim này (/media/item, ~1 KB) phát ngay; tập / liên quan điền khi danh sách về.
function mLiteItem(j) {
  if (j.src === 'hentaivs') j.page = mPage(j.page);
  j.f0 = [SRC_NAME[j.src] || j.src, j.folder].filter(Boolean).join('/');
  const o = histGet('mf:' + j.id);
  j.f = o && o.f && o.f.split('/')[0] === j.f0.split('/')[0] ? o.f : j.f0;
  if (j.upd != null) j.upd = mSec(j.upd);
  mDramaFill(j);
  j.title = capName(j.title); j.tags = capTags(j.tags); if (j.dname) j.dname = capName(j.dname);
  j._full = 1;
  return j;
}
async function mRenderWatch(id, root, lite, load) {
  const byId = M.data.video?.byId;
  let v = byId ? byId.get(id) : lite;
  if (!v) { root.innerHTML = '<div class="empty">Không tìm thấy video.</div>'; return; }
  document.title = v.title + ' – Kho Truyện';
  // Danh sách chỉ có bản gọn (không bình luận / mô tả / link có hạn — media_proxy._slim) ⇒ lấy đủ 1 mục này.
  // Server cũ không có /media/item ⇒ bỏ qua, danh sách của nó vốn đã đủ.
  if (!v._full) {
    try {
      const r = await fetch(mU(`/media/item/${v.id}`));
      if (r.ok) { const j = await r.json(); for (const k in j) if (!(k in v) || v[k] == null) v[k] = j[k]; v._full = 1; }
    } catch (e) {}
    if (!location.hash.startsWith('#/video/watch/' + id)) return; // đã rời trang trong lúc chờ
  }
  $('favBtn').href = mFavHref('video', mSrcOf(v) || mSrcOf({ f: v.f0 })); // mở thẳng trang xem (chưa có danh sách)
  const dk = mDramaKey(v);
  let eps, prev, next, all;
  const nav = () => { // cần danh sách (M.data.video)
    all = M.data.video.all;
    const real = M.data.video.byId.get(id);
    if (real && real !== v) { for (const k in v) if (!(k in real) || real[k] == null) real[k] = v[k]; v = real; } // bản lite ⇒ bản trong danh sách
    eps = dk && M.data.video.eps.get(dk);
    if (eps) { const i = eps.indexOf(v); prev = eps[i - 1]; next = eps[i + 1]; } // phim nhiều tập: trước/sau theo số tập
    else {
      const sibs = mByName(all).filter((x) => x.f === v.f), idx = sibs.indexOf(v);
      const sn = mSeriesNav(all, v);
      prev = sn.prev || sibs[idx - 1]; next = sn.next || sibs[idx + 1];
    }
  };
  if (M.data.video) nav();
  const epCls = (x) => x === v ? 'on' : mDone(mH(x.id)) ? 'done' : mPartial(mH(x.id)) ? 'part' : '';
  const epsOf = () => eps && !(v._ser && eps.length === 1) ? `<div class="eps"><div class="eps-h">Chọn tập <span>${eps.length} tập</span></div>
    <div class="ep-grid">${eps.map((x) => `<a class="ep ${epCls(x)}" href="#/video/watch/${x.id}" title="${esc(x.title)}">${x.ep}</a>`).join('')}</div></div>` : '';
  const epsHtml = `<div id="mEps">${epsOf()}</div>`;
  root.innerHTML = `
    ${mCrumbs('video', v.f, `<span${mVi(v)}>${esc(v.title)}</span>`)}
    <div class="watch">
      <div>
        <div class="player" id="mPlayerBox"></div>
        <div class="wtop"><h1${mVi(v)}>${esc(v.title)}</h1><div class="wtop-r"><span class="resume-note" id="mResumeNote" hidden></span><span class="msubs"><button class="icon-btn msub-mv" id="mSubUp" type="button" hidden title="Đưa phụ đề lên" aria-label="Đưa phụ đề lên">${icon('chevronUp')}</button><button class="icon-btn msub-mv" id="mSubDn" type="button" hidden title="Đưa phụ đề xuống" aria-label="Đưa phụ đề xuống">${icon('chevronDown')}</button><button class="icon-btn" id="mSubBtn" type="button" hidden>CC</button><button class="icon-btn" id="mSubTts" type="button" hidden title="Đọc to phụ đề tiếng Việt bằng giọng Google (phim nhỏ tiếng khi đang đọc)">${icon('speech')}</button></span>${mFavBtn(mFavId(v), 'icon-btn', ' Yêu thích')}</div></div>
        ${epsHtml}
        ${mWatchCard(v)}
        ${mComments(v)}
      </div>
      <aside class="side" id="mSide"></aside>
    </div>
    <div id="mMore"></div>`;
  mActsLoad(v, id);
  // Link có hạn ⇒ lấy link mới trước khi phát, TRỪ khi hạn ghi trong URL (e= / end= / expires=, giây hoặc ms; pat viết ",end=") còn > 10 phút:
  // lấy link mới đi qua trang nguồn mất 1–10s (đo 2026-12-07 hentaivietsub) ⇒ chỉ làm khi cần; phát lỗi thì onFail vẫn lấy lại
  const expAt = (() => { const m = /[?&,](?:e|end|expires?)=(\d{10,13})\b/.exec(v.media || ''); return m ? +m[1] * (m[1].length > 10 ? 1 : 1000) : 0; })();
  if (v.expire && !v._fresh && !(expAt > Date.now() + 600e3)) $('mPlayerBox').innerHTML = '<div class="mwait"><div class="spinner"></div>Đang lấy link mới từ trang nguồn...</div>';
  if (v.expire && !v._fresh && !(expAt > Date.now() + 600e3)) { try { if (await mResolve(v)) v._fresh = 1; } catch (e) {} }
  if (v.kind === 'hls') await mNeedHls();
  if (!$('mPlayerBox')) return; // đã rời trang trong lúc chờ
  // Chưa có danh sách ⇒ nút trước/sau luôn hiện, bấm lúc danh sách chưa về thì thôi; thẻ "Tiếp theo" gắn khi danh sách về
  const go = (x) => { if (x) location.hash = '#/video/watch/' + x.id; };
  const nextCard = () => (next ? { titleHtml: `<span${mVi(next)}>${esc(next.title)}</span>`, thumb: mThumb(next) } : null);
  const opts = {
    src: mP(v.src, v.media), kind: v.kind, id: v.id, title: v.title, poster: v.thumb ? mP(v.src, v.thumb) : '', duration: v.dur,
    onPrev: !all || prev ? () => go(prev) : null,
    onNext: !all || next ? () => go(next) : null,
    next: nextCard(),
    onFail: () => mResolve(v),
  };
  // frame (javcc, 2026-12-24): nguồn chỉ có trình phát của họ (link m3u8 mã hoá, giải mã bằng JS trong trang).
  // 1) Khung ẩn /media/frame?x=1 chạy đoạn giải mã NGAY trên máy xem ⇒ gửi link m3u8 về (mFrameSrc) ⇒ phát bằng trình phát
  //    của app như phim khác: phụ đề Việt làm sẵn từ subtitlecat theo mã phim (server jav_sub.py qua /media/sub/ahead),
  //    đọc to, lưu chỗ xem dở. Không dùng Lens (JAV không có chữ cứng trên hình).
  // 2) Không lấy được link / phát lỗi 2 lần ⇒ khung trình phát của họ (mFrameShow: đã gỡ quảng cáo, có SubViet).
  // Khung là sandbox không allow-popups (chặn cửa sổ quảng cáo), không allow-same-origin (script trang lạ không đụng được
  // dữ liệu app); qua tunnel dùng mã t như khung lướt web.
  let tk = '', fsrc = null;
  const code = v.frame ? ((String(v.title || '').match(/\b[a-z]{2,6}-\d{2,5}\b/i) || [])[0] || '').toUpperCase() : '';
  if (v.frame) {
    $('mPlayerBox').innerHTML = '<div class="mwait"><div class="spinner"></div>Đang lấy link phim...</div>';
    fetch(mU(`/media/sub/ahead/${id}?t=${(mH(id) || {}).pos || 0}`), { cache: 'no-store' }).catch(() => {});   // tìm phụ đề song song, khỏi đợi link phim
    try { tk = (await (await fetch(mU('/media/web/pxtoken'))).json()).t || ''; } catch (e) {}
    if (!$('mPlayerBox')) return;
    fsrc = await mFrameSrc(v, tk);
    if (!$('mPlayerBox')) return;
    if (fsrc) {
      v.media = fsrc; v.kind = 'hls';
      await mNeedHls();
      if (!$('mPlayerBox')) return;
      opts.src = mP(v.src, fsrc); opts.kind = 'hls';
      opts.onFail = async () => {   // link hết hạn ⇒ giải mã lại 1 lần; vẫn hỏng ⇒ khung của họ
        const u = await mFrameSrc(v, tk, true);
        if (u && u !== fsrc) { fsrc = v.media = u; return { src: mP(v.src, u), kind: 'hls' }; }
        if (M.vid === vid) M.vid = null;
        mFrameShow(box, v, tk, code);
        return null;
      };
    }
  }
  const box = $('mPlayerBox');
  if (v.frame && !fsrc) mFrameShow(box, v, tk, code);
  else M.hp = LCPlayer.mount(box, opts);
  const vid = v.frame && !fsrc ? null : M.hp.video, alive = () => box.isConnected && M.vid === vid;
  if (vid) {
    M.vid = vid; M.vidId = id; M.vidSaved = null; M.vidMoved = false;
    mLoadSub(id, vid, M_JAV_SRC.has(v.src) ? { lens: false } : {});
  }
  const fillSide = () => {
    if (!alive()) return;
    // phim nhiều tập: bỏ tập cùng bộ (đã có lưới chọn tập), bộ khác gộp thành 1 thẻ
    const rel = mDramaCollapse(mRelated(all, v, 60).filter((x) => !dk || mDramaKey(x) !== dk)).slice(0, 24), side = rel.slice(0, 10), more = rel.slice(10);
    $('mSide').innerHTML = `<h2>Video liên quan</h2>${side.map((x) => `<a class="mcard row" href="#/video/watch/${x.id}" data-id="${x.id}">
      <div class="thumb"><img data-thumb="${esc(mThumb(x))}" alt="">${x.dur ? `<span class="badge">${mDur(x.dur)}</span>` : ''}${mPct(mH(x.id)) ? `<span class="progress" style="width:${mPct(mH(x.id)) * 100}%"></span>` : ''}</div>
      <div><div class="title"${mVi(x)}>${esc(x.title)}</div><div class="sub">${esc(mLast(x.f))}</div></div></a>`).join('')}`;
    $('mMore').outerHTML = more.length ? `<section class="more"><h2>Có thể bạn thích</h2><div class="mgrid">${more.map((x) => mCardHtml(x, true)).join('')}</div></section>` : '';
    mWatchThumbs(root);
  };
  if (all) setTimeout(fillSide, 0);
  // danh sách (vài MB) giành băng thông với hls.js + đoạn video đầu ⇒ chờ phim chạy (tối đa 4s) rồi mới tải
  else if (load) new Promise((ok) => { if (!vid) return ok(); vid.addEventListener('playing', ok, { once: true }); setTimeout(ok, 4000); }).then(load).then(() => {
    if (!alive() || !M.data.video) return;
    nav();
    if (!eps && !prev && !next) { opts.onPrev = opts.onNext = null; $('mPlayerBox').querySelector('.lcp-prev')?.remove(); $('mPlayerBox').querySelector('.lcp-nextbtn')?.remove(); }
    opts.next = nextCard();
    const box = $('mEps'); if (box) box.innerHTML = epsOf(); mActsFill(v);
    fillSide();
  }, () => {});
  if (vid) {
  // Xem tiếp từ chỗ cũ — đọc hist LÚC video sẵn sàng (lịch sử máy khác có thể vừa đồng bộ về)
  vid.addEventListener('loadedmetadata', () => {
    const h = mH(id);
    if (alive() && mPartial(h) && h.pos < vid.duration - 10) mResumeAt(h.pos);
  }, { once: true });
  let last = 0;
  vid.addEventListener('timeupdate', () => { if (alive() && Math.abs(vid.currentTime - last) >= 5) { last = vid.currentTime; mSavePlayer(); } });
  vid.addEventListener('pause', () => { if (alive()) mSavePlayer(); });
  vid.addEventListener('seeked', () => { if (alive()) { last = vid.currentTime; mSavePlayer(); } });
  vid.addEventListener('ended', () => { if (!alive()) return; mSave(id, vid.duration, vid.duration); });
  }
  // Video phát ⇒ dừng đọc truyện TTS (mỗi lúc chỉ 1 thứ phát)
  $('mVTog').onclick = (e) => { const c = $('mVCard'), on = c.classList.toggle('open'); e.currentTarget.textContent = on ? 'Thu gọn' : 'Xem thêm'; };
  // Điện thoại: Thể loại chỉ hiện 2 dòng + nút "+N thể loại" (anh Thai 2026-12-11)
  const ch = root.querySelector('.vc-chips');
  if (ch && matchMedia('(max-width: 700px)').matches) {
    const a = [...ch.children], rows = [...new Set(a.map((x) => x.offsetTop))].sort((x, y) => x - y);
    if (rows.length > 2) {
      const h = rows[2] - rows[0] - 6, n = a.filter((x) => x.offsetTop >= rows[2]).length;
      ch.style.cssText = `max-height:${h}px;overflow:hidden`;
      ch.insertAdjacentHTML('afterend', `<button class="vc-tog" type="button">+${n} thể loại</button>`);
      ch.nextElementSibling.onclick = (e) => {
        const on = !!ch.style.maxHeight;
        ch.style.maxHeight = on ? '' : h + 'px';
        e.currentTarget.textContent = on ? 'Thu gọn' : `+${n} thể loại`;
      };
    }
  }
  scrollTo(0, 0);
}

// =====================================================================
// Tìm tiếng Việt ra mọi thứ tiếng, cả 3 mode (anh Thai 2026-12-23): server tra bảng tên gốc + bản dịch (kho_find.py)
// ⇒ { alts, video, img, story: Set id }. Chưa có trả lời / server tắt ⇒ vẫn tìm theo tên gốc như cũ.
// =====================================================================
const mFindC = new Map(); // câu tìm ⇒ kết quả | Promise đang chờ
const mFindKey = (q) => q.trim().toLowerCase().normalize('NFC');
const mFindGet = (q) => { const r = mFindC.get(mFindKey(q)); return r && !r.then ? r : null; };
function mFind(q) {
  const k = mFindKey(q);
  if (!k) return Promise.resolve(null);
  if (mFindC.has(k)) return Promise.resolve(mFindC.get(k));
  const p = M_READY.then(() => (M.ok ? fetch(mU('/media/find?q=' + encodeURIComponent(k)), { cache: 'no-store' }) : null))
    .then((r) => (r && r.ok ? r.json() : null)).then((d) => {
      if (!d || !d.story) { mFindC.delete(k); return null; }
      const o = { alts: d.alts, at: Date.now() };
      for (const x of ['video', 'img', 'story']) o[x] = new Set(d[x]);
      if (mFindC.size > 30) mFindC.delete(mFindC.keys().next().value);
      mFindC.set(k, o);
      setTimeout(() => mFindC.delete(k), 600e3); // 10 phút sau hỏi lại (có thể đã quét thêm mục mới)
      return o;
    }).catch(() => { mFindC.delete(k); return null; });
  mFindC.set(k, p);
  return p;
}
// Hàng "Truyện 12 · Hình ảnh 340 · Video 20" ở trang kết quả: bấm ⇒ sang mode đó, giữ nguyên chữ đang tìm
function mFindTabs(q, cur, n) { // n = số mục trang đang mở thật sự hiện (đã gộp tập / bản trùng, lọc thư mục)
  const d = q && mFindGet(q);
  if (!d) return '';
  const tab = (k, label, ic) => `<a class="tab ${k === cur ? 'active' : ''}" href="${k === 'story' ? '#/' : `${KINDS[k].base}?q=${encodeURIComponent(q)}`}" data-find="${k}" data-q="${esc(q)}">${icon(ic, 'sm')} ${label} <span class="gn">${k === cur ? n : d[k].size}</span></a>`;
  return `<div class="tabs find-tabs">${tab('story', 'Truyện', 'headphones')}${tab('img', 'Hình ảnh', 'image')}${tab('video', 'Video', 'film')}</div>${
    d.alts.length ? `<div class="find-alts">Tìm cả: ${esc(d.alts.join(' · '))}</div>` : ''}`;
}
document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-find="story"]');
  if (!a) return;
  if (!libReady) restoreLibState(); // chưa mở mode Truyện lần nào ⇒ lấy trạng thái đã nhớ trước, kẻo lát nữa nó đè mất chữ đang tìm
  Object.assign(lib, { q: a.dataset.q, page: 1, srcs: [], cats: [], tags: [] }); // bỏ bộ lọc cũ ⇒ đúng số đã báo
  libScroll = 0; saveLibState();
  if (libReady) applyFilter();
});

// =====================================================================
// Điều hướng (index.html route() gọi mRoute khi hash bắt đầu bằng #/video hoặc #/img)
// =====================================================================
const mIsRoute = (h) => /^#\/(video|img|web)(\/|\?|$)/.test(h);

// Ô tìm trên header ở mode Video / Hình ảnh (library.js gọi sang): gợi ý trong mode đang xem — đang ở danh sách thư mục
// nào thì tìm trong thư mục đó (như mode truyện tìm theo bộ lọc đang chọn); Enter / "Xem tất cả" ⇒ danh sách kết quả.
function mHeadScope() {
  const m = /^#\/(video|img)(?:\?(.*))?$/.exec(location.hash) || /^#\/(video|img)/.exec(location.hash);
  const params = new URLSearchParams(m[2] || ''), f = params.get('f') || ''; // m[2] chỉ có ở trang danh sách
  return { kind: m[1], f: M.data[m[1]]?.tree.has(f) ? f : '', params };
}
// Đang gõ: ngừng tay 0,4 giây mới hỏi server, có kết quả ⇒ vẽ lại gợi ý (nếu ô tìm còn đúng chữ đó)
let mFindT = 0;
function mFindSoon(text) {
  clearTimeout(mFindT);
  mFindT = setTimeout(() => mFind(text).then((d) => { if (d && $('searchInput').value === text && document.activeElement === $('searchInput') && !qDrop.hidden) qSuggest(); }), 400);
}
function mHeadSuggest(drop, text) {
  if (location.hash.startsWith('#/web')) { drop.hidden = true; return; } // mode Web: Enter mới lướt / lọc (web.js)
  const { kind, f } = mHeadScope(), d = M.data[kind];
  const words = mNorm(text).split(/\s+/).filter(Boolean);
  if (!words.length || !d) { drop.hidden = true; return; }
  const phrase = ' ' + words.join(' '), best = [[], [], []];
  let n = 0;
  const fd = mFindGet(text);
  if (!fd) mFindSoon(text);
  for (const v of d.all) {
    if (!mIn(v, f) || !(fd ? fd[kind].has(v.id) : words.every((w) => mSearchNorm(v).includes(w)))) continue;
    n++;
    const t = ' ' + mNorm(v.title);
    const r = t.includes(phrase) ? 0 : words.every((w) => t.includes(' ' + w)) ? 1 : 2;
    if (best[r].length < 8) best[r].push(v);
  }
  const hits = best.flat().slice(0, 8);
  drop.innerHTML = hits.length ? hits.map((v) => {
    const href = kind === 'video' ? `href="#/video/watch/${v.id}"` : `href="${mAlbumHref(v)}"`;
    const sub = [mLast(v.f), kind === 'video' ? (v.dur ? mDur(v.dur) : '') : v.chapN ? `${v.chapN} chap` : `${v.count || 0} ảnh`].filter(Boolean).join(' · ');
    return `<a class="qitem" ${href}>
      <span class="acover mthumb">${icon(kind === 'video' ? 'film' : 'image')}<img src="${esc(mThumb(v))}" alt="" loading="lazy" onerror="this.remove()"></span>
      <span class="qtext"><span class="qtitle"${mVi(v)}>${esc(v.title)}</span><span class="qsub">${esc(sub)}</span></span>
    </a>`;
  }).join('') + `<button type="button" class="qall">Xem tất cả ${n} kết quả</button>`
    : '<div class="qnone">Không có kết quả</div>';
  drop.hidden = false;
}
function mHeadCommit(text) {
  if (location.hash.startsWith('#/web')) return wHeadCommit(text);
  const { kind, params: p } = mHeadScope(); // giữ sort / thư mục / bộ lọc đang chọn, bỏ tag + về trang 1
  p.set('q', text.trim()); p.delete('g'); p.delete('page'); p.delete('seed');
  for (const k of [...p.keys()]) if (!p.get(k)) p.delete(k);
  location.hash = KINDS[kind].base + (p.size ? '?' + p : '');
}
// Mở trang danh sách mới (thư mục / diễn viên / tìm / trang số) ⇒ lên đầu trang, SAU khi vẽ (cuộn trước khi vẽ thì đà vuốt trên điện
// thoại kéo lệch lại); Back / Forward ⇒ mục lịch sử đã có dấu mv, để trình duyệt trả đúng chỗ cũ; đổi tag / sắp xếp tại chỗ ⇒ không
// nhảy (anh Thai 2026-12-28)
let mPosKey = '';
function mListTop(key) {
  const moved = key !== mPosKey, seen = history.state?.mv;
  mPosKey = key;
  if (!seen) history.replaceState({ ...history.state, mv: 1 }, '');
  if (moved && !seen) { scrollTo(0, 0); requestAnimationFrame(() => scrollTo(0, 0)); }
}
let mLastKey = '';
async function mRoute() {
  const h = location.hash, root = $('mediaView');
  const m = /^#\/(video|img)(?:\/(watch|view|manga|reels|history|fav|hidden)(?:\/([\w-]+))?)?(?:\?(.*))?$/.exec(h)
    || /^#\/(web)(?:\/(view|go|browse|fav)(?:\/([\w-]+))?)?(?:\?(.*))?$/.exec(h); // mode Web (web.js)
  if (!m) return;
  if (m[1] === 'web' || /^(watch|view|manga|reels)$/.test(m[2])) mPosKey = '';
  const [, kind, page, id, qs] = m, params = new URLSearchParams(qs || '');
  if (!(M.ok || (await M_READY, M.ok))) {
    root.innerHTML = `<div class="empty">${icon('cloud')} Chưa bật server trên máy (cửa sổ "TTS proxy", cổng 9999).<br><small>Trên máy: chạy _Tool/3. Mở web trên máy.bat. Điện thoại: chạy _Tool/10. Mo Video Anh cho dien thoai.bat trên máy (web tự nhận link server).</small></div>`;
    return;
  }
  // Rời trang xem / trình đọc ⇒ dừng video, lưu vị trí
  if (page !== 'watch') mDestroyPlayer();
  if (page !== 'view' && typeof irLeave === 'function') irLeave();
  if (page !== 'reels' && typeof rlLeave === 'function') rlLeave();
  for (const b of ['vidBtn', 'imgBtn', 'webBtn']) $(b).classList.toggle('active', b === { video: 'vidBtn', img: 'imgBtn', web: 'webBtn' }[kind]);
  if (kind === 'web') {
    if (page !== 'browse' && typeof webBrowseCleanup === 'function') webBrowseCleanup();
    $('searchInput').placeholder = 'Dán link trang truyện / tìm truyện đã đọc...';
    if (page) $('searchInput').value = '';
    $('favBtn').href = '#/web/fav'; $('histBtn').href = '#/web';
    document.querySelector('header .logo').href = '#/web';
    $('favBtn').classList.toggle('active', page === 'fav'); $('histBtn').classList.remove('active');
    mLastKey = 'web|' + (page || '') + '|' + (id || '');
    return wRoute(page, id, params, root);
  }
  $('searchInput').placeholder = kind === 'img' ? 'Tìm bộ ảnh, tag...' : 'Tìm video, tag...';
  if (page) $('searchInput').value = '';
  $('favBtn').href = KINDS[kind].base + '/fav'; $('histBtn').href = KINDS[kind].base + '/history';
  document.querySelector('header .logo').href = KINDS[kind].base; // logo ⇒ trang chủ của mode đang xem
  $('favBtn').classList.toggle('active', page === 'fav'); $('histBtn').classList.toggle('active', page === 'history');
  // Đã có danh sách ⇒ vẽ NGAY bằng bản đang có, hỏi lại server chạy ngầm (qua tunnel điện thoại mất vài giây ⇒ trước đây
  // bấm sang trang thì trang cũ đứng nguyên rồi mới nháy sang, anh Thai 2026-12-09); bản mới khác thật ⇒ vẽ lại trang này.
  // Mở thẳng trang xem chưa có danh sách ⇒ phát trước, danh sách tải SAU (xem mLiteItem); lỗi ⇒ đường thường
  if (kind === 'video' && page === 'watch' && id && !M.data.video) {
    root.innerHTML = '<div class="empty"><div class="spinner"></div>Đang mở video...</div>';
    let j = null;
    try { const r = await fetch(mU(`/media/item/${id}`)); if (r.ok) j = await r.json(); } catch (e) {}
    if (location.hash !== h) return;
    if (!M.data.video && j && j.id === id && j.media) {
      mDestroyPlayer();
      mLastKey = 'video|watch|' + id;
      return mRenderWatch(id, root, mLiteItem(j), () => mLoad('video'));
    }
  }
  const old = M.data[kind], load = mLoad(kind);
  const redraw = (p, old) => p.then((d) => {
    // chỉ vẽ lại trang danh sách (trang xem / trình đọc đang mở thì để yên, lần mở sau tự dùng bản mới)
    if (d.all !== M.data[kind]?.all || d.all === old.all || location.hash !== h || (page && page !== 'history' && page !== 'fav' && page !== 'hidden')) return;
    mRoute();
  }, () => {});
  if (old) redraw(load, old);
  else {
    root.innerHTML = '<div class="empty"><div class="spinner"></div>Đang tải danh sách...</div>';
    try { await load; } catch (e) { root.innerHTML = `<div class="empty">Không tải được danh sách: ${esc(e.message)}</div>`; return; }
    if (location.hash !== h) return; // đã chuyển trang trong lúc tải
    const cur = M.data[kind], fresh = mLoad(kind);
    if (id && !cur.byId.has(id)) { // mục vừa thêm, bản lưu chưa có ⇒ chờ bản mới
      await fresh.catch(() => {});
      if (location.hash !== h) return;
    } else redraw(fresh, cur);
  }
  const key = kind + '|' + (page || '') + '|' + (id || '');
  $('favBtn').href = mFavHref(kind, id ? mSrcOf(M.data[kind].byId.get(id)) : params.get(page === 'fav' ? 's' : 'f')?.split('/')[0]);
  if (page === 'watch') { if (key !== mLastKey || (!M.hp && !root.querySelector('.mframe'))) { mDestroyPlayer(); await mRenderWatch(id, root); } }
  else if (page === 'view') irOpen(M.data.img, id, params, root);
  else if (page === 'manga') irManga(M.data.img, id, root);
  else if (page === 'reels') rlOpen(M.data.img, id, root);
  else {
    document.title = KINDS[kind].label + ' – Kho Truyện';
    if (page === 'history') mRenderHistory(kind, params, root);
    else if (page === 'fav') mRenderFav(kind, params, root);
    else if (page === 'hidden') mRenderHidden(kind, params, root);
    else mRenderList(kind, params, root);
    mListTop([kind, page, ...['f', 's', 'q', 'mode'].map((k) => params.get(k) || ''), params.get('page') || 1].join('|')); // không ghi page = trang 1
  }
  mLastKey = key;
}
function mLeave() {
  mPosKey = '';
  mDestroyPlayer();
  if (typeof irLeave === 'function') irLeave();
  if (typeof rlLeave === 'function') rlLeave();
  mLastKey = '';
  if (typeof webBrowseCleanup === 'function') webBrowseCleanup();
  for (const b of ['vidBtn', 'imgBtn', 'webBtn']) $(b).classList.remove('active');
  $('searchInput').placeholder = 'Tìm kiếm tên truyện, tag...'; $('searchInput').value = lib.q; // trả ô tìm cho mode truyện
  $('favBtn').href = '#/favorites'; $('histBtn').href = '#/history';
  document.querySelector('header .logo').href = '#/';
}
// Lịch sử máy khác vừa đồng bộ về ⇒ vẽ lại danh sách (không vẽ lại trang xem / trình đọc)
// (khung lướt web / trang chờ mở chương: không vẽ lại — mất trang đang lướt)
window.addEventListener('histchange', (e) => { if (!histHas(e, false)) return; mRefold(); if (!$('mediaView').hidden && !/\/(watch|view|manga|reels|browse|go)[/?]/.test(location.hash)) mRoute(); });

// =====================================================================
// Dịch tiêu đề Video / Hình ảnh sang tiếng Việt (anh Thai 2026-12-07) — bật/tắt ở menu ⋯.
// Dịch trên trình duyệt bằng Google Translate (gtx, CORS *), nhiều tiêu đề / lần nối bằng xuống dòng; nhớ bản dịch ở
// localStorage. Chỉ đổi CHỮ HIỂN THỊ (dữ liệu, tìm kiếm, sắp xếp vẫn theo tên gốc); rê chuột ⇒ tooltip tên gốc.
// =====================================================================
const MTT_SEL = '.mv .mcard .title, .mv .wtop h1, .mv .crumbs b, .mv .crumbs b > span, .mv .rd-title b, .mv .mg-info h1, .cmenu .cm-t, .mthumb + .qtext .qtitle';
const MTT_VI = /[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i; // đã là tiếng Việt ⇒ bỏ qua
// Tên thư mục chữ Trung / Nhật (thư mục con bộ truyện China, mCnSeries) ⇒ LUÔN dịch, kể cả khi tắt nút dịch tiêu đề
// (anh Thai 2026-12-22). Chỉ đổi chữ hiện ra; đường dẫn thư mục (khoá hist "mf:") giữ tên gốc
const MTT_DIR_SEL = '.mv .fcard .fname, .mv .crumbs a, .mv .crumbs b, .mv .toolbar h1, [data-vi]';
const MTT_CJK = /[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}]/u;
let mTtOn = lsGet('mv-tt') === '1', mTtCache = null, mTtBusy = false, mTtSaveT = 0;
const mTtWait = new Set(), mTtFail = new Set(); // Google trả rỗng ⇒ không thử lại trong phiên (kẻo gọi lặp mãi)
let mTtErr = 0; // số lần lỗi mạng liền nhau ⇒ thử lại sau 5, 10, 20… giây (trước đây lỗi 1 lần là tên giữ chữ Trung cả phiên)
const mTtStore = () => (mTtCache ??= (() => { try { return JSON.parse(lsGet('mv-tt-cache') || '{}'); } catch (e) { return {}; } })());
function mTtScan() {
  const c = mTtStore();
  for (const el of document.querySelectorAll(mTtOn ? MTT_SEL + ', ' + MTT_DIR_SEL : MTT_DIR_SEL)) {
    if (el.dataset.tto != null || el.children.length) continue;
    const t = el.textContent.trim();
    if (!t || MTT_VI.test(t) || !/\p{L}/u.test(t) || mTtFail.has(t)) continue;
    if (!mTtOn && !el.dataset.vi && !MTT_CJK.test(t)) continue;   // nút dịch tắt ⇒ chỉ tên phim JavCC + tên thư mục chữ Trung / Nhật
    if (c[t]) { el.dataset.tto = t; el.title = t; el.textContent = capName(c[t]); } else mTtWait.add(t);
  }
  mTtPump();
}
async function mTtPump() {
  if (mTtBusy || !mTtWait.size) return;
  mTtBusy = true;
  const batch = [];
  for (const t of mTtWait) { if (batch.length >= 40 || batch.join('\n').length + t.length > 1800) break; batch.push(t); }
  batch.forEach((t) => mTtWait.delete(t));
  try {
    const tr = await mTtServer(batch) || await mTtGoogle(batch.map((t) => t.replace(/\s*\n\s*/g, ' ')));
    mTtErr = 0;
    const c = mTtStore();
    batch.forEach((t, i) => { if (tr[i] && !(MTT_CJK.test(tr[i]) && !MTT_VI.test(tr[i]))) c[t] = tr[i]; else mTtFail.add(t); });
    clearTimeout(mTtSaveT);
    mTtSaveT = setTimeout(() => lsSet('mv-tt-cache', JSON.stringify(c)), 1000);
  } catch (e) {
    console.warn('Dịch tiêu đề lỗi:', e);
    if (++mTtErr <= 6) { setTimeout(() => { mTtBusy = false; mTtScan(); }, 2500 * 2 ** mTtErr); return; } // còn "bận" tới lúc thử lại
    batch.forEach((t) => mTtFail.add(t));
  }
  mTtBusy = false;
  mTtScan(); // gắn bản dịch vừa có + dịch tiếp phần còn chờ
}
// Nhờ server dịch (tr_vi.names: cổng Google rộng hơn, nhớ chung cho mọi máy). Server tắt / bản cũ / thiếu câu ⇒ null ⇒ gtx
async function mTtServer(list) {
  if (!M.ok) return null;
  try {
    const r = await fetch(mU('/media/tr'), { method: 'POST', body: JSON.stringify(list) });
    const d = r.ok && await r.json();
    return d && list.every((t) => d[t]) ? list.map((t) => d[t]) : null;
  } catch (e) { return null; }
}
// Trả mảng bản dịch cùng thứ tự; số dòng trả về lệch (hiếm) ⇒ dịch lại từng câu
async function mTtGoogle(lines) {
  const r = await fetch('https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=vi&dt=t', {
    method: 'POST', body: new URLSearchParams({ q: lines.join('\n') }),
  });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const out = ((await r.json())[0] || []).map((s) => s[0]).join('').split('\n').map((s) => s.trim());
  if (out.length === lines.length) return out;
  if (lines.length === 1) return [out.join(' ')];
  const res = [];
  for (const l of lines) res.push((await mTtGoogle([l]))[0]);
  return res;
}
function mTtPaint() {
  $('ttBtn').innerHTML = icon('languages') + `<span>${mTtOn ? 'Hiện tiêu đề gốc' : 'Dịch tiêu đề sang tiếng Việt'}</span>`;
  $('ttBtn').title = mTtOn ? 'Đang dịch tiêu đề Video / Hình ảnh sang tiếng Việt' : 'Dịch tiêu đề Video / Hình ảnh sang tiếng Việt';
}
$('ttBtn').onclick = () => {
  mTtOn = !mTtOn;
  lsSet('mv-tt', mTtOn ? '1' : '0');
  mTtPaint();
  if (mTtOn) mTtScan();
  else {
    mTtWait.clear();
    document.querySelectorAll('[data-tto]').forEach((el) => { el.textContent = el.dataset.tto; el.removeAttribute('title'); delete el.dataset.tto; });
    mTtScan();   // tên phim JavCC + tên thư mục chữ Trung vẫn dịch
  }
};
mTtPaint();
// Nút "Cập nhật từ GitHub" (2026-12-18): server điện thoại tải bản mới nhất — code server, web, truyện, link Media
// (kho_update.py, chạy nền; server còn tự kiểm 30 phút / lần). Code server đổi ⇒ server tự bật lại (lỗi thì lùi bản cũ)
// ⇒ chờ server lên lại. Web / truyện đổi ⇒ tải lại trang để dùng bản mới.
const mSleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function mUpdState() {
  const r = await fetch(mU('/media/upd/state'), { cache: 'no-store' });
  return r.json();
}
$('mUpdBtn').onclick = async () => {
  const b = $('mUpdBtn');
  if (b.disabled) return;
  b.disabled = true;
  try {
    const r = await fetch(mU('/media/upd'), { cache: 'no-store' });
    const j0 = await r.json();
    if (!j0.ok) throw new Error(j0.err || 'HTTP ' + r.status);
    let st, shown = '';
    for (;;) {
      st = await mUpdState();
      if (!st.run) break;
      if (st.step && st.step !== shown) showToast((shown = st.step));
      await mSleep(2000);
    }
    const res = st.res || {};
    if (!res.ok) throw new Error(res.err || 'không rõ lỗi');
    const parts = [];
    if (res.web) parts.push(res.web + ' file web');
    if (res.story) parts.push(res.story + ' file truyện');
    if (res.code && res.code.length) parts.push(res.code.length + ' file code');
    if (res.media && res.media.changed) parts.push('link mới');
    if (res.restart) {
      showToast('Đã tải ' + parts.join(', ') + ' — server đang khởi động lại...');
      const t0 = Date.now();
      await mSleep(4000);
      for (;;) {  // server cũ tắt ⇒ fetch lỗi tới khi bản mới lên
        try { st = await mUpdState(); if (st.restart && !st.restart.run) break; } catch (e) { /* đang bật lại */ }
        if (Date.now() - t0 > 240000) throw new Error('server chưa lên lại sau 4 phút');
        await mSleep(2000);
      }
      if (!st.restart.ok) throw new Error('code mới lỗi ⇒ server đã lùi về bản cũ' + (st.restart.back_ok ? '' : ' (vẫn chưa chạy được)'));
    }
    if (!parts.length) { showToast('Server đã là bản mới nhất', 'success'); return; }
    showToast('Đã cập nhật: ' + parts.join(', ') + '. Tải lại trang...', 'success');
    await mSleep(1500);
    location.reload();
  } catch (e) {
    showToast('Không cập nhật được: ' + e.message, 'error');
  } finally {
    b.disabled = false;
  }
};
// Nút "Thêm link vào kho": dán link trang nguồn ⇒ server (điện thoại) nhận nguồn theo tên miền, chạy add_links của
// src_<nguồn>.py (như ô "Thêm tay" của tool PC) ⇒ ghi Media + commit, đẩy GitHub. Chạy nền trên server: đóng hộp vẫn chạy,
// mở lại thấy tiếp nhật ký. Xong ⇒ tải lại danh sách đang xem.
let mAddFrom = 0, mAddTimer = 0, mAddSeq = 0;
// Bàn phím điện thoại che nửa dưới màn hình (không co trang) ⇒ thu hộp vào phần còn thấy, nút "Lấy link" không bị lấp
function mAddFit() {
  const m = $('mAddModal'), vv = window.visualViewport;
  if (!m || m.hidden || !vv || vv.scale > 1.01) return;
  m.style.top = vv.offsetTop + 'px'; m.style.bottom = 'auto'; m.style.height = vv.height + 'px';
}
function mAddModal() {
  let m = $('mAddModal');
  if (!m) {
    m = document.createElement('div');
    m.className = 'modal'; m.id = 'mAddModal';
    m.innerHTML = `<div class="modal-box log-box">
      <div class="modal-head">${icon('plus')} Thêm link vào kho<button class="ab-btn" data-close title="Đóng">${icon('x')}</button></div>
      <p>Dán link video, bộ ảnh hoặc kênh / tag (mỗi dòng 1 link). Server tự nhận nguồn, lấy link vào kho rồi đẩy lên GitHub — PC <code>git pull</code> là có.</p>
      <textarea id="mAddText" class="madd-text" rows="4" placeholder="https://..." spellcheck="false" autocomplete="off"></textarea>
      <input id="mAddFolder" class="madd-text madd-folder" list="mAddFolders" placeholder="Thư mục lưu (để trống = như cũ; e-hentai, buondua)" spellcheck="false" autocomplete="off">
      <datalist id="mAddFolders"></datalist>
      <div class="modal-foot"><button class="icon-btn primary" id="mAddGo">${icon('plus', 'sm')} Lấy link</button></div>
      <div class="log-text madd-log" id="mAddLog"></div></div>`;
    document.body.appendChild(m);
    m.onclick = (e) => { if (e.target === m || e.target.closest('[data-close]')) m.hidden = true; };
    if (window.visualViewport) for (const ev of ['resize', 'scroll']) visualViewport.addEventListener(ev, mAddFit);
    $('mAddGo').onclick = async () => {
      const text = $('mAddText').value.trim();
      if (!text) return showToast('Chưa dán link', 'error');
      $('mAddGo').disabled = true;
      clearTimeout(mAddTimer); mAddSeq++;   // bỏ lượt hỏi nhật ký cũ đang chờ
      try {
        const f = $('mAddFolder').value.trim();
        const j = await (await fetch(mU('/media/add?u=' + encodeURIComponent(text) + (f ? '&f=' + encodeURIComponent(f) : '')), { cache: 'no-store' })).json();
        if (!j.ok) throw new Error(j.err || 'lỗi');
        mAddFrom = j.from; $('mAddLog').textContent = ''; $('mAddText').value = '';
        mAddPoll();
      } catch (e) {
        showToast('Không thêm được: ' + e.message, 'error');
        $('mAddGo').disabled = false;
        mAddPoll();
      }
    };
  }
  // gợi ý thư mục: các thư mục catalog đang có (danh sách đã tải)
  const fs = new Set();
  for (const k in M.data) for (const v of M.data[k]?.all || []) if (v.folder) fs.add(v.folder);
  $('mAddFolders').innerHTML = [...fs].sort().map((f) => `<option value="${esc(f)}">`).join('');
  m.hidden = false;
  mAddFit();
  mAddPoll();
  setTimeout(() => $('mAddText').focus(), 50);
}
async function mAddPoll() {
  clearTimeout(mAddTimer);
  const seq = ++mAddSeq;
  let j;
  try { j = await (await fetch(mU('/media/add/log?from=' + mAddFrom), { cache: 'no-store' })).json(); } catch (e) { j = null; }
  if (seq !== mAddSeq) return;   // đã có lượt hỏi mới hơn ⇒ bỏ, không thì cùng đoạn nhật ký bị ghi lặp
  const log = $('mAddLog');
  if (j && log) {
    if (j.lines.length) {
      log.textContent += (log.textContent ? '\n' : '') + j.lines.join('\n');
      log.scrollTop = log.scrollHeight;
    }
    const was = $('mAddGo').disabled;
    mAddFrom = j.next;
    $('mAddGo').disabled = j.run;
    if (was && !j.run && j.res) {  // vừa xong ⇒ tải lại danh sách
      M.loading = {}; M.loadAt = {};
      if (/^#\/(video|img)/.test(location.hash)) mRoute();
      showToast(`Xong: +${j.res.added} mục mới` + (j.res.git && !j.res.git.ok ? ' (chưa đẩy được lên GitHub)' : ''), j.res.added ? 'success' : 'info');
    }
  }
  if (j && j.run) mAddTimer = setTimeout(mAddPoll, 1500);
}
$('mAddBtn').onclick = mAddModal;
// ⋯ > Mục đã ẩn: mở theo mode đang xem (đang ở ảnh ⇒ ảnh, còn lại ⇒ video)
$('mHidBtn').onclick = () => { location.hash = (/^#\/img/.test(location.hash) ? '#/img' : '#/video') + '/hidden'; };
// Nút "Hẹn giờ quét link mới": tích nguồn + chọn giờ ⇒ server (A10) mỗi ngày tự chạy scan_new() các nguồn đó (như
// "Quét mới" của tool PC) rồi đẩy GitHub. Đổi ô nào là lưu luôn. Nhật ký dùng chung với "Thêm link" (/media/add/log).
let mSchedFrom = 0, mSchedTimer = 0;
function mSchedLast(j) {
  const l = j.last;
  if (!l) return 'Chưa quét lần nào.';
  const name = Object.fromEntries((j.srcs || []).map((s) => [s.src, s.name]));
  const per = Object.entries(l.src || {}).map(([s, v]) => `  • ${name[s] || s}: ${typeof v === 'number' ? '+' + v : v}`).join('\n');
  return `Lần quét gần nhất: ${l.at} (${l.why}) — +${l.added} mục mới` + (per ? '\n' + per : '');
}
async function mSchedLoad() {
  let j;
  try { j = await (await fetch(mU('/media/sched'), { cache: 'no-store' })).json(); } catch (e) { j = { ok: false, err: e.message }; }
  if (!j.ok) { $('mSchedList').textContent = 'Không đọc được: ' + (j.err || 'lỗi'); return; }
  $('mSchedHour').value = j.hour;
  const on = new Set(j.on);
  $('mSchedList').innerHTML = j.srcs.map((s) => `<label class="msched-item${s.ok ? '' : ' off'}">
    <input type="checkbox" value="${esc(s.src)}" ${on.has(s.src) ? 'checked' : ''} ${s.ok ? '' : 'disabled'}>
    <span class="nm">${esc(s.name)}</span><small>${s.ok ? (s.kind === 'img' ? 'Ảnh' : 'Video') : 'không chạy được'}</small></label>`).join('');
  $('mSchedLast').textContent = mSchedLast(j);
  $('mSchedGo').disabled = j.run;
}
async function mSchedSave() {
  const on = [...$('mSchedList').querySelectorAll('input:checked')].map((i) => i.value);
  try {
    const j = await (await fetch(mU(`/media/sched/set?on=${encodeURIComponent(on.join(','))}&h=${$('mSchedHour').value}`), { cache: 'no-store' })).json();
    if (!j.ok) throw new Error(j.err || 'lỗi');
    showToast(on.length ? `Đã lưu: quét ${on.length} nguồn lúc ${j.hour}:00 mỗi ngày` : 'Đã tắt hẹn giờ quét', 'success');
  } catch (e) { showToast('Không lưu được: ' + e.message, 'error'); }
}
function mSchedModal() {
  let m = $('mSchedModal');
  if (!m) {
    m = document.createElement('div');
    m.className = 'modal'; m.id = 'mSchedModal';
    m.innerHTML = `<div class="modal-box log-box">
      <div class="modal-head">${icon('clock')} Hẹn giờ quét link mới<button class="ab-btn" data-close title="Đóng">${icon('x')}</button></div>
      <p>Mỗi ngày tới giờ chọn, server tự quét mục mới của các nguồn đã tích rồi đẩy lên GitHub. Lúc đó máy / server tắt thì bật lên trong ngày sẽ chạy bù. Quét nhanh (gặp phần đã có là dừng); mỗi đêm thêm 1 nguồn quét đầy đủ, xoay vòng trong tuần.</p>
      <div class="msched-hour">Giờ chạy <select id="mSchedHour">${Array.from({ length: 24 }, (_, h) => `<option value="${h}">${h}:00</option>`).join('')}</select></div>
      <div class="msched-list" id="mSchedList">Đang tải...</div>
      <div class="msched-last" id="mSchedLast"></div>
      <div class="log-text madd-log" id="mSchedLog"></div>
      <div class="modal-foot"><button class="icon-btn primary" id="mSchedGo">${icon('refresh', 'sm')} Quét ngay</button></div></div>`;
    document.body.appendChild(m);
    m.onclick = (e) => { if (e.target === m || e.target.closest('[data-close]')) m.hidden = true; };
    m.onchange = (e) => { if (e.target.matches('#mSchedHour, #mSchedList input')) mSchedSave(); };
    $('mSchedGo').onclick = async () => {
      if (!$('mSchedList').querySelector('input:checked')) return showToast('Chưa tích nguồn nào', 'error');
      $('mSchedGo').disabled = true;
      try {
        const j = await (await fetch(mU('/media/sched/run'), { cache: 'no-store' })).json();
        if (!j.ok) throw new Error(j.err || 'lỗi');
        mSchedFrom = j.from; $('mSchedLog').textContent = '';
        mSchedPoll();
      } catch (e) {
        showToast('Không quét được: ' + e.message, 'error');
        $('mSchedGo').disabled = false;
      }
    };
  }
  m.hidden = false;
  mSchedLoad();
  mSchedPoll();
}
async function mSchedPoll() {
  clearTimeout(mSchedTimer);
  let j;
  try { j = await (await fetch(mU('/media/add/log?from=' + mSchedFrom), { cache: 'no-store' })).json(); } catch (e) { j = null; }
  const log = $('mSchedLog');
  if (j && log) {
    if (j.lines.length) {
      log.textContent += (log.textContent ? '\n' : '') + j.lines.join('\n');
      log.scrollTop = log.scrollHeight;
    }
    const was = $('mSchedGo').disabled;
    mSchedFrom = j.next;
    $('mSchedGo').disabled = j.run;
    if (was && !j.run && j.res) {  // vừa xong ⇒ tải lại danh sách + dòng "lần quét gần nhất"
      M.loading = {}; M.loadAt = {};
      if (/^#\/(video|img)/.test(location.hash)) mRoute();
      mSchedLoad();
      showToast(`Quét xong: +${j.res.added} mục mới` + (j.res.git && !j.res.git.ok ? ' (chưa đẩy được lên GitHub)' : ''), j.res.added ? 'success' : 'info');
    }
  }
  if (j && j.run && !$('mSchedModal').hidden) mSchedTimer = setTimeout(mSchedPoll, 1500);
}
$('mSchedBtn').onclick = mSchedModal;
// Thẻ / trang vẽ lại ⇒ dịch phần mới hiện (gom theo khung hình)
{
  let q = 0;
  new MutationObserver(() => { if (!q) q = requestAnimationFrame(() => { q = 0; mTtScan(); }); }).observe(document.body, { childList: true, subtree: true });
}
