// Trình đọc ảnh của mode Hình ảnh (Kho Truyện, 2026-12-07) — port từ Local Cinema public/reader.js (renderReader…).
// Ảnh = link trang nguồn qua proxy /m (media.js mP); chương truyện web (web.js) qua /media/web/img. Bỏ: ảnh nhỏ /pthumb (dải trang dùng ảnh gốc).
// Giữ: cuộn dọc (gắn/gỡ ảnh ±2 màn, ảo hoá > 300 trang), lật trang (chạm nửa trái/phải, vuốt, phím), thanh trên tự ẩn,
// "n / N" mở dải ảnh trang + ô nhảy trang, chương (vinahentai), tải trước 5 ảnh, thẻ cuối sang bộ / chương kế, nhớ trang.
// Trang chi tiết truyện chia chương #/img/manga/<id> = renderManga của Local Cinema (public/reader.js).
// Lịch sử: hist "m:<id>" = { pos: chỉ số ảnh trong CẢ bộ, d: tổng ảnh, img: true }.
let ir = null;
const IR_PRE = 5, IR_VIRT = 300, IR_CHUNK = 40;
const irIsVid = (u) => /\.(mp4|m4v|webm|mov)(\?|#|$)/i.test(u) || /video\.twimg\.com/i.test(u);
const irLs = { get: (k, d) => lsGet(k) ?? d, set: lsSet };
const irAlbum = new Map(); // id ⇒ Promise {files, chaps}
function irDetail(id) {
  if (!irAlbum.has(id)) irAlbum.set(id, fetch(mU(`/media/album/${id}`)).then((r) => (r.ok ? r.json() : null)).catch(() => null)
    .then((d) => {
      if (!d) irAlbum.delete(id);
      // danh sách bộ ảnh không còn link trang nguồn (media_proxy._slim_img) ⇒ server gửi kèm ở album
      const b = d?.page && M.data.img?.byId.get(id);
      if (b && !b.page) b.page = d.page;
      return d;
    }));
  return irAlbum.get(id);
}
const irQ = (s) => document.getElementById(s);

// ---- Xoay ngang / dọc (anh Thai 2026-12-18): nút trên thanh trình xem; thoát trình xem ⇒ tự về dọc ----
// Android: toàn màn hình + khoá xoay thật (screen.orientation.lock). iPhone / máy tính không khoá được ⇒ xoay cả khung .rd
// 90° bằng CSS (html.rd-land), khi đó #rdBody là khung cuộn (không cuộn window) ⇒ observer / cuộn / vuốt tính theo khung đó.
let irLand = '';          // '' dọc | 'native' khoá xoay thật | 'css' xoay khung bằng CSS
let irFsByRot = false;    // toàn màn hình do nút xoay bật ⇒ về dọc thì thoát luôn
const irPortraitMq = matchMedia('(orientation: portrait)');
const irCssLand = () => irLand === 'css' && irPortraitMq.matches; // máy đã tự nằm ngang ⇒ khỏi xoay CSS nữa
// Màn đang nằm ngang (đã xoay bằng nút, hoặc điện thoại tự nằm ngang) ⇒ lật trang theo trên / dưới (media.css .rd-paged .rd-nav)
const irVnav = () => !!irLand || matchMedia('(hover: none) and (orientation: landscape)').matches;
const irScroller = () => (irCssLand() ? irQ('rdBody') : null);
function irApplyLand() {
  document.documentElement.classList.toggle('rd-land', irLand === 'css');
  const b = irQ('rdRot');
  if (b) { b.classList.toggle('on', !!irLand); b.title = irLand ? 'Xoay dọc' : 'Xoay ngang'; }
}
async function irRotate() {
  if (irLand) { irUnland(); if (ir) irBuild(); return; }
  const o = screen.orientation;
  if (matchMedia('(hover: none)').matches && o?.lock) {
    try {
      if (!document.fullscreenElement) {
        const de = document.documentElement;
        await (de.requestFullscreen || de.webkitRequestFullscreen).call(de);
        irFsByRot = true;
      }
      await o.lock('landscape');
      irLand = 'native'; irApplyLand();
      return;
    } catch (e) {   // iPhone: không có toàn màn hình / khoá xoay ⇒ xoay CSS
      if (irFsByRot && document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
      irFsByRot = false;
    }
  }
  irLand = 'css'; irApplyLand();
  if (ir) irBuild();
}
function irUnland() {
  if (irLand === 'native') {
    if (irFsByRot && document.fullscreenElement) document.exitFullscreen?.().catch(() => {}); // thoát toàn màn hình = nhả khoá
    else screen.orientation?.lock?.('portrait').catch(() => {});
  }
  irFsByRot = false; irLand = ''; irApplyLand();
}
document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement && irLand === 'native') { irFsByRot = false; irLand = ''; irApplyLand(); } });
irPortraitMq.addEventListener?.('change', () => { if (irLand === 'css' && ir) irBuild(); });
const irFileIdx = (i) => ir.off + i;
// Chương web (web.js): ảnh qua /media/web/img (server tải hộ kèm Referer); luôn có '?' để onerror nối thêm &r=1
const irSrc = (i) => (ir.web ? mU(`/media/web/img/${ir.b.id}/${i}?v=1`) : mP(ir.b.src, ir.files[i]));

// =====================================================================
// Trang chi tiết truyện chia chương: #/img/manga/<id> — bố cục theo trang truyện vinahentai (anh Thai chốt 2026-12-07):
// bìa trái | tên, #mã, kẻ ngang, Tình trạng / Tác giả / Dịch giả (chip + số truyện) / Cập nhật "x trước" / Thể loại (8 chip +
// "…" mở hết) / Tổng quan (lượt xem, thích, số ảnh) / nút Yêu thích (viền) + Đọc từ đầu + Đọc mới nhất; dưới: Giới thiệu, chương.
// album json { files, chaps:[{t, i}], meta:{alt, desc, doujinshi, characters, upd, code, views?, likes?} };
// index (b): tags, authors, translators, status, chapN, upd (giây — mLoad đã đổi)
// =====================================================================
const irNameCnt = new WeakMap(); // data.all ⇒ Map("a|tên" / "t|tên" ⇒ số truyện)
function irCount(all, k, name) {
  let m = irNameCnt.get(all);
  if (!m) {
    irNameCnt.set(all, (m = new Map()));
    for (const v of all) for (const [p, arr] of [['a', v.authors], ['t', v.translators]]) for (const x of arr || []) m.set(p + '|' + x, (m.get(p + '|' + x) || 0) + 1);
  }
  return m.get(k + '|' + name) || 0;
}
const IR_TAG_TOP = 8;
// "Cùng tác giả" (chung ≥ 1 tác giả, mới cập nhật trước) + "Có thể bạn thích" (cùng nguồn, nhiều thể loại chung nhất;
// thứ tự cố định theo id để mở lại không nhảy) — mỗi mục tối đa 6
function irRelated(data, b) {
  const au = new Set(b.authors || []), tg = new Set(b.tags || []);
  const same = au.size ? data.all.filter((x) => x !== b && x.f === b.f && (x.authors || []).some((a) => au.has(a)))
    .sort((x, y) => (y.upd || y.at || 0) - (x.upd || x.at || 0)).slice(0, 6) : [];
  const skip = new Set([b, ...same]), r = mSeeded(parseInt(b.id.slice(0, 8), 16) % 2147483646 + 1);
  const like = tg.size ? data.all.filter((x) => !skip.has(x) && x.f === b.f && x.tags?.length)
    .map((x) => ({ x, s: x.tags.filter((t) => tg.has(t)).length + r() })).filter((o) => o.s >= 2)
    .sort((p, q) => q.s - p.s).slice(0, 6).map((o) => o.x) : [];
  return { same, like };
}
const irRelRow = (x) => `<a class="mg-rel" href="${mAlbumHref(x)}" data-id="${x.id}">
  <span class="mg-rc"><img src="${esc(mP(x.src, x.cover))}" alt="" loading="lazy" onerror="this.remove()"></span>
  <span class="mg-rt"><b>${esc(x.title)}</b><span class="mg-rd">${x.chapN ? x.chapN + ' chap' : (x.count || 0) + ' ảnh'}${x.status ? ' · ' + esc(x.status) : ''}</span></span></a>`;
async function irManga(data, id, root) {
  const b = data.byId.get(id);
  if (!b) { root.innerHTML = '<div class="empty">Không tìm thấy bộ ảnh.</div>'; return; }
  const want = location.hash;
  root.innerHTML = '<div class="empty"><div class="spinner"></div>Đang mở...</div>';
  const d = await irDetail(id);
  if (location.hash !== want) return; // đã rời trang trong lúc tải
  if (!d?.chaps?.length) {
    if (d && b.src === 'ehentai') return irGallery(data, b, d, root);
    location.replace('#/img/view/' + id); return; // không chia chương ⇒ đọc thẳng
  }
  document.title = b.title + ' – Kho Truyện';
  const m = d.meta || {}, h = mH(id), total = d.files.length;
  const cs = d.chaps.map((c, k) => ({ t: c.t, s: c.i, n: (d.chaps[k + 1] ? d.chaps[k + 1].i : total) - c.i }));
  let reading = -1;
  if (h && !mDone(h) && h.pos > 0) { reading = 0; while (reading + 1 < cs.length && cs[reading + 1].s <= h.pos) reading++; }
  const chHref = (k) => `#/img/view/${id}?c=${k + 1}`;
  // Tác giả / dịch giả ⇒ danh sách cùng nguồn tìm theo tên; thể loại ⇒ lọc tag
  const listHref = (o) => esc('#/img?' + new URLSearchParams({ f: b.f, ...o }));
  const people = (arr, k) => arr.map((x) => `<a class="mg-chip" href="${listHref({ q: x })}">${esc(x)}<span class="mg-n">${irCount(data.all, k, x)}</span></a>`).join('');
  const plain = (arr) => arr.map((x) => `<span class="mg-chip">${esc(x)}</span>`).join('');
  const row = (label, body) => (body ? `<div class="mg-row"><span class="mg-k">${label}:</span><div class="mg-v">${body}</div></div>` : '');
  const tags = b.tags || [];
  const tagHtml = tags.map((g, i) => `<a class="mg-chip${i >= IR_TAG_TOP ? ' mg-x' : ''}" href="${listHref({ g })}">${esc(g)}</a>`).join('')
    + (tags.length > IR_TAG_TOP ? `<button class="mg-chip mg-dots" id="mgTagMore" title="Xem hết thể loại">…</button><button class="mg-chip" id="mgTagN">+${tags.length - IR_TAG_TOP}</button>` : '');
  const upd = b.upd || mSec(m.upd || 0);
  const stats = [m.views != null ? `<span>${icon('eye', 'sm')} ${Number(m.views).toLocaleString('vi-VN')}</span>` : '',
    m.likes != null ? `<span>${icon('thumbsUp', 'sm')} ${Number(m.likes).toLocaleString('vi-VN')}</span>` : '',
    `<span title="Số chương">${icon('bookOpen', 'sm')} ${cs.length}</span>`,
    `<span title="Số ảnh">${icon('image', 'sm')} ${total.toLocaleString('vi-VN')}</span>`].join('');
  const desc = String(m.desc || '').trim();
  const { same, like } = irRelated(data, b);
  const newFirst = irLs.get('mv-mg-sort', 'new') === 'new';
  const order = newFirst ? cs.map((c, k) => k).reverse() : cs.map((c, k) => k);
  root.innerHTML = `
    ${mCrumbs('img', b.f, esc(b.title))}
    <div class="mg">
      <div class="mg-top">
        <div class="mg-cover"><img src="${esc(mP(b.src, b.cover))}" alt=""></div>
        <div class="mg-info">
          <div class="mg-head">
            <h1>${esc(b.title)}</h1>
            ${m.alt ? `<div class="mg-alt">${esc(m.alt)}</div>` : ''}
            ${m.code != null ? `<div class="mg-code">#${esc(m.code)}</div>` : ''}
          </div>
          ${row('Tình trạng', b.status ? `<b>${esc(b.status)}</b>` : '')}
          ${row('Tác giả', b.authors?.length ? people(b.authors, 'a') : '')}
          ${row('Dịch giả', b.translators?.length ? people(b.translators, 't') : '')}
          ${row('Doujinshi', m.doujinshi?.length ? plain(m.doujinshi) : '')}
          ${row('Nhân vật', m.characters?.length ? plain(m.characters) : '')}
          ${row('Cập nhật', upd ? `<b title="${new Date(upd * 1000).toLocaleString('vi-VN')}">${mAgo(upd)}</b>` : '')}
          ${row('Thể loại', tags.length ? `<div class="mg-tags" id="mgTags">${tagHtml}</div>` : '')}
          ${row('Tổng quan', `<div class="mg-stats">${stats}</div>`)}
          <div class="mg-btns">
            ${mFavBtn(id, 'mg-btn mg-out', ' Yêu thích')}
            ${reading >= 0 ? `<a class="mg-btn mg-fill" href="${chHref(reading)}">Đọc tiếp ${esc(cs[reading].t)}</a>` : `<a class="mg-btn mg-fill" href="${chHref(0)}">Đọc từ đầu</a>`}
            ${reading >= 0 ? `<a class="mg-btn mg-fill" href="${chHref(0)}">Đọc từ đầu</a>` : ''}
            <a class="mg-btn mg-fill" href="${chHref(cs.length - 1)}">Đọc mới nhất</a>
            ${b.page ? `<a class="mg-btn mg-out mg-ic" href="${esc(b.page)}" target="_blank" rel="noopener noreferrer" title="Mở trang gốc">${icon('globe', 'sm')}</a>` : ''}
          </div>
        </div>
      </div>
      <div class="mg-cols"><div class="mg-main">
      ${desc ? `<h2 class="mg-h">${icon('sparkles')} Giới Thiệu</h2><div class="mg-desc" id="mgDesc">${esc(desc)}</div><button class="mg-more" id="mgMore" hidden>Xem thêm</button>` : ''}
      <div class="mg-h mg-h2"><h2>${icon('list')} Danh sách chương (${cs.length})</h2>
        <button class="mg-btn mg-out mg-sm" id="mgSort">${newFirst ? 'Mới nhất trước' : 'Cũ nhất trước'}</button></div>
      <div class="mg-chaps">${order.map((k) => `<a class="mg-ch ${k === reading ? 'on' : ''}" href="${chHref(k)}"><b>${esc(cs[k].t)}</b><span>${k === reading ? '<em>Đang đọc</em> · ' : ''}${cs[k].n} trang</span></a>`).join('')}</div>
      </div><aside class="mg-side">
        ${same.length ? `<h2 class="mg-h">${icon('user')} Cùng tác giả</h2><div class="mg-box">${same.map(irRelRow).join('')}</div>` : ''}
        ${like.length ? `<h2 class="mg-h">${icon('thumbsUp')} Có thể bạn thích</h2><div class="mg-box">${like.map(irRelRow).join('')}</div>` : ''}
      </aside></div>
    </div>`;
  // Thể loại dài ⇒ 8 chip đầu + "…" / "+N" bấm mở hết
  for (const t of [irQ('mgTagMore'), irQ('mgTagN')]) if (t) t.onclick = () => { irQ('mgTags').classList.add('open'); irQ('mgTagMore').remove(); irQ('mgTagN').remove(); };
  // Mô tả dài ⇒ thu gọn 4 dòng + "Xem thêm"
  const dsc = irQ('mgDesc'), more = irQ('mgMore');
  if (dsc && dsc.scrollHeight > dsc.clientHeight + 4) { more.hidden = false; more.onclick = () => { dsc.classList.add('open'); more.remove(); }; }
  irQ('mgSort').onclick = () => { irLs.set('mv-mg-sort', newFirst ? 'old' : 'new'); irManga(data, id, root); };
  // Chương đang đọc ⇒ cuộn khung danh sách tới đó (không cuộn cả trang)
  const on = root.querySelector('.mg-ch.on'), box = on?.parentElement;
  if (on) box.scrollTop = on.offsetTop - box.offsetTop - box.clientHeight / 2 + on.offsetHeight / 2;
  // Mô tả ngắn của thẻ liên quan nằm trong file ảnh từng bộ ⇒ tải sau, lần lượt
  for (const el of root.querySelectorAll('.mg-rel[data-id]')) {
    irDetail(el.dataset.id).then((x) => { const t = String(x?.meta?.desc || '').trim(); if (t && el.isConnected) el.querySelector('.mg-rd').textContent = t; });
  }
  scrollTo(0, 0);
}

// ---- Trang chi tiết bộ e-hentai #/img/manga/<id> (anh Thai 2026-12-20): giống trang gallery gốc — bìa | bảng thông tin
// (thể loại, uploader, ngày đăng, bản cha, ngôn ngữ, dung lượng, số trang, lượt thích, đánh giá) | tag theo nhóm
// (female: / male: / other:… ⇒ bấm = danh sách e-hentai lọc theo tag đó). Thông tin nằm ở album meta (tool tải ghi:
// src_ehentai.py _info_html / fill_info); bộ chưa có meta ⇒ chỉ hiện tag phẳng của index. Dưới: các bản khác cùng truyện
// (gộp bản trùng: media.js mDupMark), cùng tác giả, có thể bạn thích.
const IR_NS = [['language', 'Ngôn ngữ'], ['parody', 'Parody'], ['character', 'Nhân vật'], ['group', 'Nhóm'], ['artist', 'Tác giả'],
  ['cosplayer', 'Cosplayer'], ['male', 'Nam'], ['female', 'Nữ'], ['mixed', 'Hỗn hợp'], ['other', 'Khác'], ['reclass', 'Phân loại lại'],
  ['temp', 'Tạm'], ['misc', 'Khác']];
const IR_CAT_CLS = { Doujinshi: 'c1', Manga: 'c2', 'Artist CG': 'c3', 'Game CG': 'c4', Western: 'c5', 'Non-H': 'c6', 'Image Set': 'c7',
  Cosplay: 'c8', 'Asian Porn': 'c9', Misc: 'c0' };
const IR_LANG_VI = { japanese: 'Tiếng Nhật', english: 'Tiếng Anh', chinese: 'Tiếng Trung', korean: 'Tiếng Hàn', vietnamese: 'Tiếng Việt',
  spanish: 'Tiếng Tây Ban Nha', portuguese: 'Tiếng Bồ Đào Nha', russian: 'Tiếng Nga', french: 'Tiếng Pháp', thai: 'Tiếng Thái',
  italian: 'Tiếng Ý', german: 'Tiếng Đức', indonesian: 'Tiếng Indonesia', ukrainian: 'Tiếng Ukraina', polish: 'Tiếng Ba Lan' };
const irSize = (n) => (n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(2) + ' GiB' : n >= 1024 ** 2 ? (n / 1024 ** 2).toFixed(1) + ' MiB' : Math.round(n / 1024) + ' KiB');
function irGallery(data, b, d, root) {
  const id = b.id, m = d.meta || {}, h = mH(id), total = d.files.length;
  document.title = b.title + ' – Kho Truyện';
  const srcRoot = (b.f0 || b.f || '').split('/')[0];
  const tagHref = (g) => esc('#/img?' + new URLSearchParams({ f: srcRoot, g }));
  const row = (label, body) => (body ? `<tr><th>${label}:</th><td>${body}</td></tr>` : '');
  const cat = capName(m.cat || (b.tags || [])[0] || '');
  // tag theo nhóm (meta.ntags "ns:tên"); chưa có ⇒ tag phẳng của index (bỏ thể loại đứng đầu)
  const groups = new Map();
  if (m.ntags?.length) for (const t of m.ntags) { const k = t.indexOf(':'); const ns = k > 0 ? t.slice(0, k) : 'misc'; (groups.get(ns) || groups.set(ns, []).get(ns)).push(t.slice(k + 1)); }
  else if (b.tags?.length) groups.set('misc', b.tags.filter((t) => t !== cat));
  const nsName = Object.fromEntries(IR_NS);
  const nsOrder = [...groups.keys()].sort((a, c) => (IR_NS.findIndex(([k]) => k === a) + 1 || 99) - (IR_NS.findIndex(([k]) => k === c) + 1 || 99));
  const tagsHtml = nsOrder.map((ns) => `<tr><th>${esc(nsName[ns] || ns)}:</th><td>${groups.get(ns).map(capName).map((t) =>
    `<a class="mg-chip eh-tag" href="${tagHref(t)}" title="Danh sách e-hentai có tag “${esc(t)}”">${esc(t)}</a>`).join('')}</td></tr>`).join('');
  const lang = m.lang || b.lang || '';
  const r = +m.rating || 0;
  const stars = r ? `<span class="eh-stars" title="${r.toFixed(2)}">${'★'.repeat(Math.round(r))}<i>${'★'.repeat(5 - Math.round(r))}</i></span> <b>${r.toFixed(2)}</b>${m.rcount ? ` <small>(${m.rcount} lượt)</small>` : ''}` : '';
  const ext = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)} ${icon('globe', 'sm')}</a>`;
  const newer = b.newer && data.byId.get(b.newer);
  const reading = h && !mDone(h) && h.pos > 0;
  // các bản khác cùng truyện (nhóm gộp bản trùng) + bản cũ / mới của gallery
  const key = (x) => x.dupOf || x.id;
  const vers = (data.raw || data.all).filter((x) => x !== b && x.src === b.src && key(x) === key(b));
  const verRow = (x) => `<a class="mg-rel" href="${mAlbumHref(x)}" data-id="${x.id}">
    <span class="mg-rc"><img src="${esc(mP(x.src, x.cover))}" alt="" loading="lazy" onerror="this.remove()"></span>
    <span class="mg-rt"><b>${esc(capName(x.orig || x.title))}</b><span class="mg-rd">${esc(IR_LANG_VI[x.lang] || x.lang || '')}${x.lang ? ' · ' : ''}${x.count || 0} ảnh${x.newer ? ' · bản cũ' : ''}</span></span></a>`;
  const { same, like } = irRelated(data, b);
  root.innerHTML = `
    ${mCrumbs('img', b.f, esc(b.title))}
    <div class="mg eh">
      <div class="mg-top">
        <div class="mg-cover"><img src="${esc(mP(b.src, b.cover))}" alt=""></div>
        <div class="mg-info">
          <div class="mg-head">
            <h1>${esc(b.title)}</h1>
            ${b.orig && capName(b.orig) !== b.title ? `<div class="mg-alt">${esc(capName(b.orig))}</div>` : ''}
            ${m.jtitle ? `<div class="mg-alt">${esc(m.jtitle)}</div>` : ''}
          </div>
          <div class="eh-grid">
            <table class="eh-meta">
              ${row('Thể loại', cat ? `<a class="eh-cat ${IR_CAT_CLS[cat] || 'c0'}" href="${tagHref(cat)}">${esc(cat)}</a>` : '')}
              ${row('Uploader', m.uploader ? ext('https://e-hentai.org/uploader/' + encodeURIComponent(m.uploader), m.uploader) : '')}
              ${row('Đã đăng', b.at ? esc(new Date(b.at * 1000).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })) : '')}
              ${row('Bản cha', m.parent ? ext(m.parent, m.parent.replace(/^https?:\/\/[^/]+\/g\//, '').replace(/\/$/, '')) : 'Không có')}
              ${row('Bản mới hơn', newer ? `<a href="${mAlbumHref(newer)}">${esc(newer.title)}</a>` : '')}
              ${row('Ngôn ngữ', lang ? esc(IR_LANG_VI[lang] || lang) : '')}
              ${row('Dung lượng', m.size ? irSize(m.size) : '')}
              ${row('Số trang', `${total.toLocaleString('vi-VN')} trang`)}
              ${row('Lượt thích', m.favs != null ? `${Number(m.favs).toLocaleString('vi-VN')} lần` : '')}
              ${row('Đánh giá', stars)}
            </table>
            ${tagsHtml ? `<table class="eh-tags">${tagsHtml}</table>` : ''}
          </div>
          <div class="mg-btns">
            ${mFavBtn(id, 'mg-btn mg-out', ' Yêu thích')}
            ${reading ? `<a class="mg-btn mg-fill" href="#/img/view/${id}?p=${h.pos + 1}">Đọc tiếp trang ${h.pos + 1}/${total}</a>` : ''}
            <a class="mg-btn ${reading ? 'mg-out' : 'mg-fill'}" href="#/img/view/${id}?p=1">Đọc từ đầu</a>
            ${b.page ? `<a class="mg-btn mg-out mg-ic" href="${esc(b.page)}" target="_blank" rel="noopener noreferrer" title="Mở trang gốc">${icon('globe', 'sm')}</a>` : ''}
          </div>
        </div>
      </div>
      <div class="mg-cols"><div class="mg-main">
        ${vers.length ? `<h2 class="mg-h">${icon('languages')} Các bản khác (${vers.length})</h2><div class="mg-box">${vers.map(verRow).join('')}</div>` : ''}
      </div><aside class="mg-side">
        ${same.length ? `<h2 class="mg-h">${icon('user')} Cùng tác giả</h2><div class="mg-box">${same.map(irRelRow).join('')}</div>` : ''}
        ${like.length ? `<h2 class="mg-h">${icon('thumbsUp')} Có thể bạn thích</h2><div class="mg-box">${like.map(irRelRow).join('')}</div>` : ''}
      </aside></div>
    </div>`;
  scrollTo(0, 0);
}

// web: chương truyện web (web.js webView) = { b, files, prevB, nextB, chapters } — không cần danh mục / album của server media
async function irOpen(data, id, params, root, web = null) {
  const b = web ? web.b : data.byId.get(id);
  if (!b) { root.innerHTML = '<div class="empty">Không tìm thấy bộ ảnh.</div>'; return; }
  const want = location.hash;
  // Cùng bộ + cùng chương ⇒ chỉ nhảy trang (đổi ?p) không dựng lại
  const ck = params.get('c') || '';
  if (ir && ir.b === b && ir.ck === ck && root.contains(irQ('rd'))) { if (params.get('p')) irGo(Math.max(0, +params.get('p') - 1)); return; }
  irLeave(true); // đổi bộ / chương trong trình xem ⇒ giữ nguyên ngang / dọc
  document.documentElement.classList.add('reading');
  if (window.visualViewport && !window.irZoomWatch) {
    window.irZoomWatch = true;
    visualViewport.addEventListener('resize', () => document.documentElement.classList.toggle('rd-zoom', visualViewport.scale > 1.01));
  }
  root.innerHTML = '<div class="empty"><div class="spinner"></div>Đang mở...</div>';
  const d = web ? { files: web.files } : await irDetail(id);
  if (location.hash !== want) return;
  if (!d || !d.files || !d.files.length) { document.documentElement.classList.remove('reading'); root.innerHTML = '<div class="empty">Không lấy được danh sách ảnh của bộ này.</div>'; return; }
  let files = d.files, off = 0, chapT = '', ci = -1, prevB = null, nextB = null, chapters = [];
  // Bộ có video (twitter): trình đọc chỉ hiện ảnh, video xem ở màn lướt (reels.js); toàn video ⇒ sang lướt luôn
  const vidN = b.vids ? files.filter(irIsVid).length : 0;
  if (vidN) {
    files = files.filter((u) => !irIsVid(u));
    if (!files.length) { location.replace('#/img/reels/' + id); return; }
  }
  const h0 = mH(id), histPage = mDone(h0) || !h0 ? 0 : h0.pos || 0;
  if (d.chaps && d.chaps.length) {
    // Truyện chia chương: chỉ nạp ảnh của chương đang chọn (?c=số chương, không có ⇒ chương theo lịch sử)
    const cs = d.chaps.map((c, k) => ({ t: c.t, s: c.i, n: (d.chaps[k + 1] ? d.chaps[k + 1].i : files.length) - c.i }));
    ci = ck ? Math.min(cs.length - 1, Math.max(0, +ck - 1)) : Math.max(0, cs.findIndex((c) => histPage >= c.s && histPage < c.s + c.n));
    const c = cs[ci];
    off = c.s; chapT = c.t;
    files = files.slice(c.s, c.s + c.n);
    const chHref = (k) => `#/img/view/${id}?c=${k + 1}`;
    if (cs[ci - 1]) prevB = { href: chHref(ci - 1), title: cs[ci - 1].t };
    if (cs[ci + 1]) nextB = { href: chHref(ci + 1), title: cs[ci + 1].t };
    chapters = cs.map((x, k) => ({ t: x.t, href: chHref(k), cur: k === ci }));
  } else if (web) {
    ({ prevB, nextB, chapters } = web);
  } else {
    const sibs = mByName(data.all).filter((x) => x.f === b.f), si = sibs.indexOf(b);
    if (sibs[si - 1]) prevB = { href: '#/img/view/' + sibs[si - 1].id, title: sibs[si - 1].title };
    if (sibs[si + 1]) nextB = { href: '#/img/view/' + sibs[si + 1].id, title: sibs[si + 1].title };
  }
  const chap = ci >= 0 || !!web;
  document.title = b.title + ' – Kho Truyện';
  const hp = histPage - off;
  const start = params.get('p') ? Math.min(files.length - 1, Math.max(0, +params.get('p') - 1)) : hp >= 0 && hp < files.length ? hp : 0;
  ir = { b, ck, web, files, off, chap, total: vidN ? files.length : d.files.length, cur: start, saved: h0 ? histPage : -1, mode: irLs.get('mv-rmode', 'scroll'), obs: [], prevB, nextB, saveT: null, hideT: null };

  root.innerHTML = `
    <div class="rd" id="rd">
      <div class="rd-bar" id="rdBar">
        <div class="rd-row">
          <button class="rd-btn" id="rdBack" title="Quay lại">${icon('left')}</button>
          <div class="rd-title"><b>${esc(b.title)}</b><span class="sub">${web ? esc(b.f) : chap ? esc(chapT) : esc(mLast(b.f))}</span></div>
          <button class="rd-pageno" id="rdPageNo" title="Nhảy tới trang"></button>
          ${vidN ? `<a class="rd-pageno rd-sw" id="rdReels" href="#/img/reels/${id}" title="Lướt video">${icon('film', 'sm')} ${vidN}</a>` : ''}
          ${mFavBtn(web ? b.favKey : b.id, 'rd-btn')}
          <button class="rd-btn" id="rdSay"></button>
          <button class="rd-btn" id="rdRot" title="Xoay ngang">${icon('rotateCw')}</button>
          <button class="rd-btn rd-morebtn" id="rdMoreBtn" title="Thêm" aria-label="Thêm">${icon('moreH')}</button>
          <div class="rd-more" id="rdMore">
            <button class="rd-btn" id="rdMode" title="Đổi kiểu đọc"></button>
            ${b.page ? `<a class="rd-btn" href="${esc(b.page)}" target="_blank" rel="noopener noreferrer" title="Mở trang nguồn">${icon('globe')}<span class="rd-ml">Mở trang nguồn</span></a>` : ''}
            <button class="rd-btn" id="rdFs" title="Toàn màn hình">${icon('maximize')}<span class="rd-ml">Toàn màn hình</span></button>
            ${imtMenuHtml(b.src)}
          </div>
        </div>
        ${chap ? `<div class="rd-chap" id="rdChapRow">
          ${prevB ? `<a class="rd-btn" href="${esc(prevB.href)}" title="Chương trước">${icon('left')}</a>` : `<span class="rd-btn off">${icon('left')}</span>`}
          ${chapters.length ? `<select id="rdChap" aria-label="Chọn chương">${chapters.map((c) => `<option value="${esc(c.href)}" ${c.cur ? 'selected' : ''}>${esc(c.t)}</option>`).join('')}${chapters.some((c) => c.cur) ? '' : '<option selected disabled>Chương đang đọc</option>'}</select>` : '<span class="rd-chap-sp"></span>'}
          ${nextB ? `<a class="rd-btn" href="${esc(nextB.href)}" title="Chương sau">${icon('right')}</a>` : `<span class="rd-btn off">${icon('right')}</span>`}
        </div>` : ''}
      </div>
      <div class="rd-body" id="rdBody"></div>
      <div class="rd-strip" id="rdStrip" hidden>
        <div class="rd-strip-h">
          <form id="rdJump"><span>Trang</span><input type="number" min="1" max="${files.length}" inputmode="numeric"><span>/ ${files.length}</span><button class="icon-btn primary" type="submit">Đi</button></form>
          <button class="rd-btn" id="rdStripX" title="Đóng">${icon('x')}</button>
        </div>
        <div class="rd-strip-list" id="rdStripList"></div>
      </div>
      <div class="rd-mtst" id="rdMtSt" hidden></div>
      ${start > 0 ? `<div class="rd-toast" id="rdToast">Đọc tiếp từ trang ${start + 1}</div>` : ''}
    </div>`;
  // Đọc theo chương ⇒ Back về trang chi tiết truyện (thay mục lịch sử, Local Cinema rdBack)
  irQ('rdBack').onclick = () => (web ? (inApp > 0 ? history.back() : (location.hash = '#/web')) : chap ? location.replace('#/img/manga/' + id) : inApp > 0 ? history.back() : (location.hash = mFolderLink('img', b.f)));
  irQ('rdReels')?.addEventListener('click', (e) => { e.preventDefault(); location.replace('#/img/reels/' + id); });
  irQ('rdPageNo').onclick = () => (irQ('rdStrip').hidden ? irStripOpen() : irStripClose());
  irQ('rdMode').onclick = () => { ir.mode = ir.mode === 'scroll' ? 'page' : 'scroll'; irLs.set('mv-rmode', ir.mode); irBuild(); };
  irQ('rdFs').onclick = () => { const de = document.documentElement; if (document.fullscreenElement) document.exitFullscreen(); else (de.requestFullscreen || de.webkitRequestFullscreen)?.call(de); };
  irQ('rdRot').onclick = irRotate;
  irApplyLand();
  irQ('rdMoreBtn').onclick = (e) => { e.stopPropagation(); irQ('rdMore').classList.toggle('open'); };
  irQ('rdMore').addEventListener('click', () => irQ('rdMore').classList.remove('open'));
  irQ('rd').addEventListener('click', (e) => { if (!e.target.closest('#rdMore, #rdMoreBtn')) irQ('rdMore').classList.remove('open'); });
  setTimeout(() => irQ('rdToast')?.remove(), 2500);
  irQ('rdStripX').onclick = irStripClose;
  irQ('rdJump').onsubmit = (e) => {
    e.preventDefault();
    const n = Math.round(+e.target.querySelector('input').value);
    if (n) { irGo(Math.min(files.length, Math.max(1, n)) - 1); irStripClose(); }
  };
  // Đổi chương thay mục lịch sử (Back không đi qua từng chương đã đọc)
  if (chap) {
    if (irQ('rdChap')) irQ('rdChap').onchange = (e) => location.replace(e.target.value);
    irQ('rdChapRow').querySelectorAll('a.rd-btn').forEach((a) => (a.onclick = (e) => { e.preventDefault(); location.replace(a.getAttribute('href')); }));
  }

  // ---- Thanh trên ẩn / hiện: cuộn xuống ẩn, cuộn lên / chạm / rê lên mép trên / tới cuối ⇒ hiện ----
  const R = irQ('rd'), bar = irQ('rdBar');
  let barHover = false, lastY = scrollY;
  const canHide = () => !R.classList.contains('rd-stripon') && !barHover && document.activeElement !== irQ('rdChap') && !irQ('rdMore').classList.contains('open');
  const show = (auto = true) => {
    R.classList.remove('rd-idle');
    clearTimeout(ir?.hideT);
    if (auto && ir) ir.hideT = setTimeout(() => { if (canHide()) R.classList.add('rd-idle'); }, 3000);
  };
  const hide = () => { if (canHide()) { clearTimeout(ir?.hideT); R.classList.add('rd-idle'); } };
  ir.hideBar = hide; // lật từng trang không cuộn được để ẩn ⇒ irStep ẩn thanh trên mỗi lần lật (anh Thai 2026-12-20)
  // Lật từng trang: thanh đã ẩn mà chạm dải trên cùng (chỗ thanh nằm) ⇒ hiện thanh, KHÔNG lật — trước đây chạm đó trúng vùng lật
  // nên ảnh lật tiếp, thanh ẩn mãi, không thoát được (anh Thai 2026-12-22). Trang video: chạm giữa là bật tiếng ⇒ cũng nhờ dải này
  // Trạng thái thanh lấy lúc ngón chạm xuống: chạm còn bắn mousemove giả trước click ⇒ bộ nghe mousemove mép trên đã hiện thanh rồi
  let idleAtDown = false;
  R.addEventListener('pointerdown', () => { idleAtDown = R.classList.contains('rd-idle'); }, true);
  ir.topTap = (e) => {
    if (!idleAtDown ||!(irCssLand() ? e.clientX > innerWidth - 110 : e.clientY < 110)) return false;
    show(); return true;
  };
  bar.addEventListener('mouseenter', () => { barHover = true; show(false); });
  bar.addEventListener('mouseleave', () => { barHover = false; show(); });
  R.addEventListener('mousemove', (e) => { if (irCssLand() ? e.clientX > innerWidth - 110 : e.clientY < 110) show(); });
  irQ('rdBody').addEventListener('click', (e) => {
    if (e.target.closest('a, button, video, .rd-nav')) return;
    if (Date.now() - mLastScroll < 350) return; // chạm để dừng trang đang trôi
    if (imtTap(e.target)) return;               // ảnh đã dịch: chạm ⇒ ảnh gốc ⇄ bản dịch (imt.js)
    R.classList.contains('rd-idle') ? show() : hide();
  });
  ir.onScroll = () => {
    if (!ir || ir.mode !== 'scroll') return;
    const sc = irScroller(), y = sc ? sc.scrollTop : scrollY, dy = y - lastY;
    lastY = y;
    if ((sc ? sc.clientHeight : innerHeight) + y >= (sc ? sc.scrollHeight : document.documentElement.scrollHeight) - 160) return show(false);
    if (dy < -8) show();
    else if (dy > 8 && y > 80) hide();
  };
  addEventListener('scroll', ir.onScroll, { passive: true });
  irQ('rdBody').addEventListener('scroll', ir.onScroll, { passive: true }); // xoay ngang CSS: cuộn trong khung
  R.style.setProperty('--rdbar', bar.offsetHeight + 'px');
  show();
  irBuild();
  imtBind();
  imtSayBind();
}

// Trang i: ảnh, hoặc mp4 (twitter) tự phát tắt tiếng lặp lại — bấm bật tiếng, có thanh tua
function irMedia(i) {
  const u = ir.files[i];
  if (irIsVid(u)) {
    const v = document.createElement('video');
    v.muted = true; v.loop = true; v.playsInline = true; v.preload = 'metadata';
    v.src = irSrc(i);
    v.onclick = (e) => { e.stopPropagation(); v.muted = !v.muted; if (v.paused) v.play().catch(() => {}); };
    const wrap = document.createElement('div');
    wrap.className = 'rd-vid';
    const bar = document.createElement('div');
    bar.className = 'rd-seek';
    bar.innerHTML = '<i></i>';
    const fill = bar.firstChild;
    const showT = () => { if (v.duration) fill.style.width = v.currentTime / v.duration * 100 + '%'; };
    v.ontimeupdate = showT;
    const seek = (e) => {
      const r = bar.getBoundingClientRect(), f = irCssLand() ? (e.clientY - r.top) / r.height : (e.clientX - r.left) / r.width; // xoay ngang: thanh nằm dọc trên màn
      if (v.duration) { v.currentTime = Math.min(1, Math.max(0, f)) * v.duration; showT(); }
    };
    bar.onpointerdown = (e) => { e.stopPropagation(); e.preventDefault(); bar.setPointerCapture(e.pointerId); bar.classList.add('drag'); seek(e); };
    bar.onpointermove = (e) => { if (bar.hasPointerCapture(e.pointerId)) seek(e); };
    bar.onpointerup = bar.onpointercancel = () => bar.classList.remove('drag');
    bar.onclick = (e) => e.stopPropagation();
    for (const ev of ['touchstart', 'touchend']) bar.addEventListener(ev, (e) => e.stopPropagation(), { passive: true });
    wrap.append(v, bar);
    return wrap;
  }
  const img = document.createElement('img');
  img.decoding = 'async'; img.alt = '';
  const tr = imtCached(i);   // đang bật Dịch và trang đã dịch xong ⇒ hiện bản dịch luôn (imt.js)
  if (tr) { img.dataset.orig = irSrc(i); img.classList.add('rd-mtd'); }
  img.src = tr || irSrc(i);
  // Ảnh lỗi (link chết / trang nguồn chặn) ⇒ thử lại 1 lần sau 1,5s rồi hiện ô báo lỗi
  img.onerror = () => {
    if (!img.dataset.retry) { img.dataset.retry = 1; setTimeout(() => { img.src = irSrc(i) + '&r=1'; }, 1500); return; }
    img.replaceWith(Object.assign(document.createElement('div'), { className: 'rd-err', textContent: `Không tải được trang ${i + 1}` }));
  };
  return img;
}

function irBuild() {
  for (const o of ir.obs) o.disconnect();
  ir.obs = [];
  ir.fillChunk = null;
  const body = irQ('rdBody'), root = irScroller(); // xoay ngang CSS ⇒ observer đo theo khung cuộn (toạ độ trong khung đã xoay)
  body.ontouchstart = body.ontouchend = null;
  irQ('rdMode').innerHTML = icon(ir.mode === 'scroll' ? 'square' : 'alignJustify') + `<span class="rd-ml">${ir.mode === 'scroll' ? 'Lật từng trang' : 'Cuộn dọc'}</span>`;
  irQ('rdMode').title = ir.mode === 'scroll' ? 'Chuyển sang lật từng trang' : 'Chuyển sang cuộn dọc';
  body.className = 'rd-body ' + (ir.mode === 'scroll' ? 'rd-scroll' : 'rd-paged');
  const endCard = irEndHtml();
  if (ir.mode === 'scroll') {
    const n = ir.files.length, virt = n > IR_VIRT;
    ir.ph = [];
    const pageHtml = (i) => `<div class="rd-page" data-i="${i}"${ir.ph[i] ? ` style="aspect-ratio:auto;height:${ir.ph[i]}px"` : ''}></div>`;
    if (virt) {
      let h = '';
      for (let c = 0; c * IR_CHUNK < n; c++) h += `<div class="rd-chunk" data-c="${c}" style="aspect-ratio:2/${3 * Math.min(IR_CHUNK, n - c * IR_CHUNK)}"></div>`;
      body.innerHTML = h + endCard;
    } else body.innerHTML = ir.files.map((f, i) => pageHtml(i)).join('') + endCard;
    // Gắn ảnh khi trang cách màn hình ≤ 2 màn, ra xa thì gỡ (giữ nguyên chiều cao khung) ⇒ RAM nhẹ
    const load = new IntersectionObserver((ents) => {
      const hs = new Map();
      for (const e of ents) if (!e.isIntersecting && e.target.firstChild) hs.set(e.target, e.target.offsetHeight);
      for (const e of ents) {
        const el = e.target, i = +el.dataset.i;
        if (e.isIntersecting && !el.firstChild) {
          const m = irMedia(i);
          const fit = () => { el.style.aspectRatio = 'auto'; el.style.height = ''; };
          const im = m.tagName === 'IMG' ? m : null, vd = m.querySelector?.('video');
          if (im) im.addEventListener('load', fit); else if (vd) vd.onloadedmetadata = fit;
          el.appendChild(m);
        } else if (!e.isIntersecting && el.firstChild) {
          el.style.height = (hs.get(el) ?? el.offsetHeight) + 'px';
          const m = el.querySelector('video'); if (m) { m.pause(); m.removeAttribute('src'); m.load(); }
          el.replaceChildren();
        }
      }
    }, { root, rootMargin: '200% 0px' });
    const curObs = new IntersectionObserver((ents) => { for (const e of ents) if (e.isIntersecting) irSetCur(+e.target.dataset.i); }, { root, rootMargin: '-40% 0px -59% 0px' });
    const vidObs = new IntersectionObserver((ents) => { for (const e of ents) { const v = e.target.querySelector('video'); if (v) e.isIntersecting ? v.play().catch(() => {}) : v.pause(); } }, { root, threshold: 0.3 });
    const hasVid = ir.files.some(irIsVid);
    const watch = (el) => { load.observe(el); curObs.observe(el); if (hasVid && irIsVid(ir.files[+el.dataset.i])) vidObs.observe(el); };
    const unwatch = (el) => { load.unobserve(el); curObs.unobserve(el); vidObs.unobserve(el); };
    ir.obs.push(load, curObs, vidObs);
    if (!virt) body.querySelectorAll('.rd-page').forEach(watch);
    else {
      ir.fillChunk = (ch) => {
        if (ch.classList.contains('on')) return;
        const s0 = +ch.dataset.c * IR_CHUNK, e0 = Math.min(n, s0 + IR_CHUNK);
        let h = '';
        for (let i = s0; i < e0; i++) h += pageHtml(i);
        ch.innerHTML = h;
        ch.classList.add('on');
        ch.style.aspectRatio = 'auto'; ch.style.height = '';
        for (const el of ch.children) watch(el);
      };
      const chunkObs = new IntersectionObserver((ents) => {
        const meas = new Map();
        for (const e of ents) {
          const ch = e.target;
          if (e.isIntersecting || !ch.classList.contains('on')) continue;
          meas.set(ch, { h: ch.offsetHeight, ph: [...ch.children].map((el) => (el.style.aspectRatio === 'auto' ? el.offsetHeight : 0)) });
        }
        for (const e of ents) {
          const ch = e.target;
          if (e.isIntersecting) { ir.fillChunk(ch); continue; }
          const m = meas.get(ch);
          if (!m) continue;
          [...ch.children].forEach((el, j) => {
            unwatch(el);
            const v = el.querySelector('video'); if (v) { v.pause(); v.removeAttribute('src'); v.load(); }
            if (m.ph[j]) ir.ph[+el.dataset.i] = m.ph[j];
          });
          ch.replaceChildren();
          ch.classList.remove('on');
          ch.style.height = m.h + 'px';
        }
      }, { root, rootMargin: '300% 0px' });
      body.querySelectorAll('.rd-chunk').forEach((ch) => chunkObs.observe(ch));
      ir.obs.push(chunkObs);
    }
    irPageEl(ir.cur)?.scrollIntoView({ block: 'start' });
    irSetCur(ir.cur, true);
  } else {
    // Lật từng trang: bấm nửa trái / phải, vuốt ngang rõ ràng (≥ 80px, nhanh < 600ms, 1 ngón), phím ← →
    body.innerHTML = '<div class="rd-stage" id="rdStage"></div><button class="rd-nav prev" aria-label="Trang trước"></button><button class="rd-nav next" aria-label="Trang sau"></button>';
    body.querySelector('.rd-nav.prev').onclick = (e) => { if (!ir.topTap?.(e)) irStep(-1); };
    body.querySelector('.rd-nav.next').onclick = (e) => { if (!ir.topTap?.(e)) irStep(1); };
    let sw = null;
    // gán thuộc tính (không addEventListener) ⇒ dựng lại (đổi kiểu đọc / xoay) không chồng thêm bộ nghe ⇒ 1 lần vuốt 1 trang
    body.ontouchstart = (e) => { const t = e.touches[0]; sw = e.touches.length === 1 ? { x: t.clientX, y: t.clientY, at: Date.now() } : null; };
    body.ontouchend = (e) => {
      if (!sw) return;
      const t = e.changedTouches[0], dt = Date.now() - sw.at;
      let dx = t.clientX - sw.x, dy = t.clientY - sw.y;
      if (irCssLand()) [dx, dy] = [dy, -dx]; // khung xoay 90°: ngang của ảnh = dọc của màn
      sw = null;
      if (dt >= 600) return;
      if (Math.abs(dx) >= 80 && Math.abs(dx) > 2 * Math.abs(dy)) irStep(dx < 0 ? 1 : -1);
      else if (irVnav() && Math.abs(dy) >= 60 && Math.abs(dy) > 2 * Math.abs(dx)) irStep(dy < 0 ? 1 : -1); // nằm ngang: vuốt lên = trang sau
    };
    irShowPage(ir.cur);
    scrollTo(0, 0); body.scrollTop = 0;
  }
}
function irShowPage(i) {
  const stage = irQ('rdStage');
  if (!stage) return;
  if (i >= ir.files.length) { stage.innerHTML = irEndHtml(); irSetCur(ir.files.length - 1); return; }
  stage.replaceChildren(irMedia(i));
  const v = stage.querySelector('video'); if (v) v.play().catch(() => {});
  irSetCur(i);
}
// Tải trước 5 ảnh kế (theo số trang, không theo khoảng cách màn hình) — giữ tham chiếu Image để trình duyệt không huỷ
function irPreload(i) {
  const pre = ir.pre || (ir.pre = new Map());
  for (const k of pre.keys()) if (k < i - 1) pre.delete(k);
  for (let k = i + 1; k <= i + IR_PRE && k < ir.files.length; k++) {
    if (irIsVid(ir.files[k]) || pre.has(k)) continue;
    const im = new Image();
    im.decoding = 'async';
    im.src = irSrc(k);
    pre.set(k, im);
  }
}
function irEndHtml() {
  const unit = ir.chap ? 'chương' : 'bộ';
  const next = ir.nextB
    ? `<div class="sub">Hết ${unit} này</div><a class="icon-btn primary" href="${esc(ir.nextB.href)}">Đọc tiếp: ${esc(ir.nextB.title)} ${icon('right')}</a>`
    : `<div class="sub">Hết ${unit} này · ${ir.chap ? 'Đây là chương cuối' : 'Đây là bộ cuối trong thư mục'}</div>`;
  return `<div class="rd-end">${next}</div>`;
}
function irStep(dir) {
  if (!ir || ir.mode !== 'page') return;
  const n = ir.cur + dir;
  if (n < 0) return;
  ir.hideBar?.();
  if (n >= ir.files.length) { if (!document.querySelector('#rdStage .rd-end')) irShowPage(ir.files.length); return; }
  irShowPage(n);
}
function irPageEl(i) {
  const body = irQ('rdBody');
  if (!body) return null;
  let el = body.querySelector(`.rd-page[data-i="${i}"]`);
  if (!el && ir.fillChunk) {
    const ch = body.querySelector(`.rd-chunk[data-c="${Math.floor(i / IR_CHUNK)}"]`);
    if (ch) { ir.fillChunk(ch); el = body.querySelector(`.rd-page[data-i="${i}"]`); }
  }
  return el;
}
function irGo(i) {
  if (!ir) return;
  if (ir.mode === 'page') irShowPage(i);
  else { irPageEl(i)?.scrollIntoView({ block: 'start' }); irSetCur(i); }
}
function irSetCur(i, silent = false) {
  if (!ir) return;
  ir.cur = i;
  irPreload(i);
  imtWant(i);
  const pn = irQ('rdPageNo');
  if (pn) pn.textContent = `${i + 1} / ${ir.files.length}`;
  if (silent) return;
  clearTimeout(ir.saveT);
  ir.saveT = setTimeout(irSave, 1000);
}
// saved = trang đã lưu / trang mở lại theo lịch sử ⇒ chưa lật trang nào thì KHÔNG ghi (ghi ⇒ trang cũ mang giờ mới, đè vị trí mới của máy khác)
function irSave() {
  if (!ir || irFileIdx(ir.cur) === ir.saved) return;
  ir.saved = irFileIdx(ir.cur);
  mSave(ir.b.id, ir.saved, ir.total, true);
}
// Lịch sử máy khác vừa về ⇒ bộ đang mở mà chưa lật thêm trang nào thì nhảy tới trang mới (cùng chương)
addEventListener('histchange', () => {
  const h = ir && mH(ir.b.id);
  if (!h || mDone(h) || irFileIdx(ir.cur) !== Math.max(0, ir.saved) || h.pos === ir.saved) return;
  const i = h.pos - ir.off;
  if (i < 0 || i >= ir.files.length) return;
  ir.saved = h.pos;
  irGo(i);
});
document.addEventListener('visibilitychange', () => { if (document.hidden && ir && ir.cur > 0) irSave(); });

// ---- Dải ảnh trang (bấm "n / N"): ảo hoá, chỉ dựng ô quanh vùng đang thấy ±40, tải tối đa 2 ảnh / lần ----
function irStripOpen() {
  const strip = irQ('rdStrip'), list = irQ('rdStripList');
  if (!ir || !strip) return;
  strip.hidden = false;
  irQ('rd').classList.add('rd-stripon');
  strip.querySelector('input').value = ir.cur + 1;
  irThumbStrip(list, ir.files.length, ir.cur, (i) => irSrc(i), (i) => { irGo(i); irStripClose(); }, () => !!ir);
}
function irStripClose() {
  const strip = irQ('rdStrip');
  if (strip) strip.hidden = true;
  irQ('rd')?.classList.remove('rd-stripon');
}
function irThumbStrip(list, n, cur, srcOf, onPick, alive) {
  let st = list._ts;
  if (!st) {
    st = list._ts = { done: new Set(), q: [], busy: 0, from: -1, to: -1, pitch: 0 };
    list.innerHTML = '<span class="rd-th-pad"></span><span class="rd-th-pad"></span>';
    list.onclick = (e) => { const t = e.target.closest('.rd-th'); if (t) onPick(+t.dataset.k); };
    const cell = (k) => `<button class="rd-th" data-k="${k}"><span class="rd-th-img">${st.done.has(k) ? `<img src="${esc(srcOf(k))}" alt="">` : ''}</span><span class="rd-th-n">${k + 1}</span></button>`;
    const pump = () => {
      while (st.busy < 2 && st.q.length) {
        const k = st.q.shift();
        if (!alive() || st.done.has(k) || k < st.from || k >= st.to) continue;
        if (irIsVid(ir.files[k])) { st.done.add(k); continue; }
        st.busy++;
        const img = new Image();
        img.onload = () => { st.busy--; st.done.add(k); list.querySelector(`.rd-th[data-k="${k}"] .rd-th-img`)?.replaceChildren(img); pump(); };
        img.onerror = () => { st.busy--; pump(); };
        img.src = srcOf(k);
      }
    };
    const c0w = () => st.pitch - (parseFloat(getComputedStyle(list).columnGap) || 0);
    st.render = () => {
      if (!st.pitch) {
        list.firstElementChild.insertAdjacentHTML('afterend', cell(0));
        const c = list.children[1];
        st.pitch = c.offsetWidth + (parseFloat(getComputedStyle(list).columnGap) || 0);
        c.remove();
      }
      const pl = parseFloat(getComputedStyle(list).paddingLeft) || 0;
      const first = Math.floor(Math.max(0, list.scrollLeft - pl) / st.pitch), vis = Math.ceil(list.clientWidth / st.pitch) + 1;
      const from = Math.max(0, first - 40), to = Math.min(n, first + vis + 40);
      if (from === st.from && to === st.to) return;
      st.from = from; st.to = to;
      const [a, z] = [list.firstElementChild, list.lastElementChild];
      a.style.width = Math.max(0, from * st.pitch - (st.pitch - c0w())) + 'px';
      z.style.width = Math.max(0, (n - to) * st.pitch - (st.pitch - c0w())) + 'px';
      a.hidden = !from; z.hidden = to >= n;
      let h = '';
      for (let k = from; k < to; k++) h += cell(k);
      while (a.nextElementSibling !== z) a.nextElementSibling.remove();
      a.insertAdjacentHTML('afterend', h);
      list.querySelector(`.rd-th[data-k="${st.cur}"]`)?.classList.add('on');
      st.q = [];
      for (let dd = 0; dd < to - from; dd++) for (const k of [first + dd, first - 1 - dd]) if (k >= from && k < to && !st.done.has(k)) st.q.push(k);
      pump();
    };
    list.addEventListener('scroll', () => { if (alive()) st.render(); }, { passive: true });
  }
  st.cur = cur;
  list.querySelectorAll('.rd-th.on').forEach((t) => t.classList.remove('on'));
  st.from = st.to = -1;
  st.render();
  const pl = parseFloat(getComputedStyle(list).paddingLeft) || 0;
  list.scrollTo({ left: Math.max(0, pl + cur * st.pitch - (list.clientWidth - st.pitch) / 2), behavior: 'instant' });
  st.render();
  list.querySelector(`.rd-th[data-k="${cur}"]`)?.classList.add('on');
}

// Rời trình đọc ⇒ lưu trang, dừng mp4, gỡ observer
function irLeave(keep = false) {
  if (!keep && irLand) irUnland(); // thoát trình xem ⇒ tự về dọc
  if (!ir) { document.documentElement.classList.remove('reading'); return; }
  clearTimeout(ir.saveT);
  if (ir.cur > 0) irSave();
  imtStop();
  for (const o of ir.obs) o.disconnect();
  for (const im of ir.pre?.values() || []) im.src = '';
  document.querySelectorAll('#rdBody video').forEach((v) => { v.pause(); v.removeAttribute('src'); v.load(); });
  clearTimeout(ir.hideT);
  if (ir.onScroll) { removeEventListener('scroll', ir.onScroll); irQ('rdBody')?.removeEventListener('scroll', ir.onScroll); }
  ir = null;
  document.documentElement.classList.remove('reading', 'rd-zoom');
}
addEventListener('pagehide', () => { if (ir && ir.cur > 0) irSave(); });
document.addEventListener('keydown', (e) => {
  if (ir && e.key === 'Escape' && !irQ('rdStrip')?.hidden) { e.preventDefault(); irStripClose(); return; }
  if (!ir || e.ctrlKey || e.altKey || e.metaKey || e.target.closest?.('input, textarea, select')) return;
  if (ir.mode === 'page') {
    if (['ArrowRight', 'ArrowDown', 'PageDown', ' '].includes(e.key)) { e.preventDefault(); irStep(1); }
    else if (['ArrowLeft', 'ArrowUp', 'PageUp'].includes(e.key)) { e.preventDefault(); irStep(-1); }
  } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault(); irGo(Math.min(ir.files.length - 1, Math.max(0, ir.cur + (e.key === 'ArrowRight' ? 1 : -1))));
  }
});
