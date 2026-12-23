// Mode Web của Kho Truyện (2026-12-08) — port chế độ Web của Local Cinema (public/reader.js renderWebHome / renderWebBrowse /
// webGo + các hàm gom truyện). Server: _Tool/6-Đọc truyện TTS/web_mode.py (đi chung server media, qua tunnel cần ?k=).
// Route: #/web (dán link + đã đọc gần đây) | #/web/fav (yêu thích) | #/web/go?u= (mở trang chương)
//        #/web/view/<id> (đọc — trình đọc ảnh ireader.js) | #/web/browse?u= (lướt web trong app qua /media/px)
// Khác Local Cinema: danh sách chương nằm ở server (điện thoại / PC), tiến độ đọc + yêu thích nằm trong hist (history.js,
// đồng bộ Gist): tiến độ "m:<id chương>" (như bộ ảnh), yêu thích theo BỘ truyện "fav:m:<webSeriesKey>".
// Dịch ảnh: nút Dịch trong menu ⋯ của trình đọc (imt.js) thay cho Google Dịch hình ảnh của exe.
const webGoHref = (u) => '#/web/go?' + new URLSearchParams({ u });
const webBrowseHref = (u) => '#/web/browse?' + new URLSearchParams({ u });
const wLs = { get: (k, d) => lsGet(k) ?? d, set: lsSet };
// Danh sách chương nằm riêng trên từng server (web_data) ⇒ PC / S21 không thấy của nhau (anh Thai 2026-12-18).
// Mỗi lần đọc 1 chương ghi thêm "w:<id>" = {u, ti, h, st, n} vào hist (đồng bộ Gist như tiến độ) ⇒ trang Web gộp danh sách
// server với các chương đã đọc ở máy / server khác; bấm chương server này chưa có ⇒ mở theo link (server tải lại).
// id chương = sha1(link) (web_mode._cid) ⇒ cùng id trên mọi server ⇒ tiến độ "m:<id>" khớp luôn.
function webRemember(c) {
  const o = histGet('w:' + c.id);
  if (o && o.u === c.url && o.ti === c.title && Date.now() - (o.t || 0) < 60e3) return;
  histSet('w:' + c.id, { u: c.url, ti: c.title, h: c.host, st: c.story || undefined, n: c.count });
}
function webSynced(list) {
  const have = new Set(list.map((c) => c.id));
  const at = (c) => Math.max(histGet('w:' + c.id)?.t || 0, histGet('m:' + c.id)?.t || 0);
  const extra = Object.entries(hist).filter(([k, h]) => k.startsWith('w:') && !h.del && h.u && !have.has(k.slice(2)))
    .map(([k, h]) => ({ id: k.slice(2), url: h.u, title: h.ti || h.u, host: h.h || '', story: h.st, count: h.n || 0, remote: true }));
  if (!extra.length) return list;
  const all = [...list, ...extra];
  const pos = new Map(all.map((c, i) => [c.id, i]));
  return all.sort((a, b) => at(b) - at(a) || pos.get(a.id) - pos.get(b.id));
}
// Chương có trên server này mà hist chưa có "w:" (đọc trước 2026-12-18, chỉ nằm trong web_data của server) hoặc lưu sai
// (st suy sai lúc hentai18 bị gộp nhầm, đã sửa 2026-12-18) ⇒ ghi vào hist để máy / server khác thấy. GIỮ giờ đọc cũ
// (c.at của server) ⇒ thứ tự không xáo; sửa mục cũ thì t + 1 (gộp hist: t lớn hơn thắng). Mục đã xoá ở máy khác ⇒ để yên.
function webBackfill(list) {
  let n = 0;
  for (const c of list) {
    const k = 'w:' + c.id, o = hist[k];
    const want = { u: c.url, ti: c.title, h: c.host, st: c.story || undefined, n: c.count };
    if (!o) hist[k] = { ...want, t: Math.round((c.at || 0) * 1000) || Date.now() };
    else if (o.del) continue;
    else if (o.u !== want.u || o.ti !== want.ti || o.st !== want.st || o.n !== want.n) hist[k] = { ...o, ...want, t: (o.t || 0) + 1 };
    else continue;
    n++;
  }
  if (n) { lsSet('hist', JSON.stringify(hist)); syncSoon(true); }
}
const webChapHref = (c) => (c.remote ? webGoHref(c.url) : '#/web/view/' + c.id);

// Ô địa chỉ: có dấu chấm, không dấu cách ⇒ địa chỉ web; còn lại ⇒ tìm Google (server đổi sang DuckDuckGo bản HTML)
function webNormUrl(s) {
  s = String(s || '').trim();
  if (!s) return '';
  if (/^https?:\/\//i.test(s)) return s;
  if (!/\s/.test(s) && /\.[a-z]{2,}(\/|$|:)/i.test(s)) return 'https://' + s;
  return 'https://www.google.com/search?hl=vi&q=' + encodeURIComponent(s);
}
const webIsSearch = (u) => /^https:\/\/(www\.google\.[a-z.]+\/search\?|html\.duckduckgo\.com\/html)/.test(u);

// ---- Điều hướng (media.js mRoute gọi khi hash bắt đầu bằng #/web) ----
function wRoute(page, id, params, root) {
  if (page !== 'browse') webBrowseCleanup();
  document.documentElement.classList.toggle('wb-on', page === 'browse');
  if (page === 'view') return webView(id, params, root);
  if (page === 'go') return webGo(params, root);
  if (page === 'browse') return renderWebBrowse(params, root);
  return renderWebHome(params, root, page === 'fav');
}
// Ô tìm trên header ở mode Web: không gợi ý; Enter ⇒ link thì lướt luôn, chữ thì lọc danh sách đã đọc
function wHeadCommit(text) {
  const q = text.trim();
  location.hash = /^https?:\/\//i.test(q) ? webBrowseHref(q) : '#/web' + (q ? '?' + new URLSearchParams({ q }) : '');
}

// =====================================================================
// Trang Web: dán link + "Đã đọc gần đây" / "Yêu thích" (gom theo trang web ⇒ truyện ⇒ chương)
// =====================================================================
async function renderWebHome(params, root, fav = false) {
  document.title = (fav ? 'Yêu thích' : 'Web') + ' – Kho Truyện';
  const q = (params.get('q') || '').trim();
  $('searchInput').value = q;
  if (/^https?:\/\//i.test(q)) { location.replace(webBrowseHref(q)); return; } // dán link vào ô tìm ⇒ lướt luôn
  const app = location.href.split('#')[0];
  root.innerHTML = `
    <div class="web-home">
      <form class="web-url" id="webForm">
        ${icon('globe')}
        <input id="webUrl" type="text" inputmode="url" autocomplete="off" placeholder="Nhập địa chỉ trang truyện hoặc từ khoá tìm kiếm">
        <button class="icon-btn" type="button" id="webPaste" title="Dán link vừa chép">${icon('clipboardPaste')} Dán</button>
        <button class="icon-btn" type="submit" value="browse">Lướt</button>
        <button class="icon-btn primary" type="submit" value="read" title="Lưu truyện vào danh sách rồi mở trình đọc">${icon('bookOpen')} Đọc</button>
      </form>
      <div class="sub web-hint">Dán link chương hoặc trang truyện rồi bấm “Đọc” để lưu vào danh sách và đọc luôn (dịch ảnh: menu ⋯ trong trình đọc). “Lướt” mở trang bằng trình duyệt (nhanh như bình thường) — gặp chương muốn đọc thì gửi link về app (hướng dẫn bên dưới).
        <button class="linklike" type="submit" form="webForm" value="proxy">Lướt ngay trong app (qua server)</button></div>
      <details class="web-send">
        <summary>${icon('share')} Gửi chương từ trình duyệt về app (cài 1 lần)</summary>
        <b>Cách 1 — Nút Chia sẻ (Phím tắt iPhone)</b>
        <ol class="sub">
          <li>Mở app Phím tắt → bấm + → đặt tên “Đọc bằng Kho Truyện”.</li>
          <li>Bấm ⓘ → bật “Hiển thị trong Bảng chia sẻ”, phần nhận chỉ chọn “URL” và “Trang web Safari”.</li>
          <li>Thêm tác vụ “Mã hoá URL” (đầu vào: Đầu vào phím tắt).</li>
          <li>Thêm tác vụ “Mở URL”: dán địa chỉ dưới đây rồi chèn biến “URL đã mã hoá” vào cuối.</li>
        </ol>
        <div class="web-copy"><input readonly value="${esc(app + '#/web/go?u=')}"><button class="icon-btn" type="button" data-copy>Chép</button></div>
        <p class="sub">Dùng: đang ở chương trên Safari → bấm Chia sẻ → “Đọc bằng Kho Truyện”.</p>
        <b>Cách 2 — Dấu trang (Safari / Chrome)</b>
        <ol class="sub">
          <li>Thêm dấu trang (trang nào cũng được), đặt tên “📥 Kho Truyện”.</li>
          <li>Sửa dấu trang đó → thay địa chỉ bằng đoạn dưới đây.</li>
        </ol>
        <div class="web-copy"><input readonly value="${esc(`javascript:location.href='${app}#/web/go?u='+encodeURIComponent(location.href)`)}"><button class="icon-btn" type="button" data-copy>Chép</button></div>
        <p class="sub">Dùng: đang ở chương → mở Dấu trang → bấm “📥 Kho Truyện”.</p>
      </details>
      <div class="toolbar">
        <h1>${icon(fav ? 'heart' : 'history')} ${fav ? 'Truyện yêu thích' : 'Đã đọc gần đây'}</h1>
        <span class="spacer"></span>
        <button class="icon-btn" id="webCheck" title="Server tự kiểm tra mỗi 6 giờ — bấm để kiểm tra ngay">${icon('refresh')} <span>Kiểm tra chương mới</span></button>
        <div class="tabs"><a class="tab ${fav ? '' : 'active'}" href="#/web">Gần đây</a><a class="tab ${fav ? 'active' : ''}" href="#/web/fav">Yêu thích</a></div>
      </div>
      <div class="wlist" id="webList"><div class="empty-sm">Đang tải...</div></div>
    </div>`;
  $('webForm').onsubmit = (e) => {
    e.preventDefault();
    const u = webNormUrl($('webUrl').value);
    if (!u) return;
    // "Đọc": server tải trang + lấy ảnh rồi mở trình đọc; "Lướt": trình duyệt thật; "proxy": khung lướt qua server
    const go = e.submitter?.value;
    if (go === 'read' && !webIsSearch(u)) location.hash = webGoHref(u);
    else if (go === 'proxy') location.hash = webBrowseHref(u);
    else window.open(u, '_blank', 'noopener');
  };
  // Nút "Dán": web mở qua http (Tailscale) thì trình duyệt không cho đọc clipboard ⇒ xoá ô + focus, chạm ô 1 lần ra "Dán"
  $('webPaste').onclick = async () => {
    const inp = $('webUrl');
    try {
      const t = (await navigator.clipboard.readText()).trim();
      if (t) { inp.value = t; inp.focus(); return; }
    } catch (e) {}
    inp.value = '';
    inp.placeholder = matchMedia('(pointer: coarse)').matches ? 'Chạm vào ô này → chọn “Dán”' : 'Nhấn Ctrl+V để dán';
    inp.focus();
  };
  // Nút "Chép": http ⇒ iPhone không cho navigator.clipboard ⇒ chọn chữ + execCommand('copy')
  root.querySelectorAll('[data-copy]').forEach((b) => b.onclick = () => {
    const inp = b.previousElementSibling;
    inp.focus(); inp.setSelectionRange(0, inp.value.length);
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) {}
    if (!ok && navigator.clipboard) navigator.clipboard.writeText(inp.value).then(() => {}, () => {});
    b.textContent = ok || navigator.clipboard ? 'Đã chép' : 'Giữ để chép';
  });
  // Kiểm tra chương mới ngay: server kiểm tra lần lượt từng truyện ⇒ hiện tiến độ, xong thì vẽ lại danh sách
  const want = location.hash, checkBtn = $('webCheck');
  const watchCheck = async (run) => {
    let s = null;
    try { s = await (await fetch(mU('/media/web/check' + (run ? '?run=1' : '')))).json(); } catch (e) {}
    if (!s || location.hash !== want || !$('webCheck')) return false;
    webNewDot(s.n);
    if (s.running) {
      checkBtn.disabled = true;
      checkBtn.querySelector('span').textContent = s.total ? `Đang kiểm tra ${s.done}/${s.total}…` : 'Đang kiểm tra…';
      setTimeout(() => watchCheck(false).then((done) => done && mRoute()), 2500);
      return false;
    }
    return true;
  };
  checkBtn.onclick = () => watchCheck(true);
  watchCheck(false); // đang kiểm tra ngầm ⇒ hiện tiến độ luôn
  let list = [];
  try { list = await (await fetch(mU('/media/web/list'))).json(); } catch (e) {}
  if (location.hash !== want) return;
  if (Array.isArray(list)) webBackfill(list);
  list = webSynced(Array.isArray(list) ? list : []);
  if (fav) list = list.filter((c) => favOn('m:' + webSeriesKey(c)));
  if (q) { const w = mNorm(q); list = list.filter((c) => mNorm(c.title + ' ' + c.host).includes(w)); }
  const box = $('webList');
  if (!box) return;
  const favB = (c) => mFavBtn(webSeriesKey(c), 'wfav'); // khoá từ đường dẫn URL (không có " < >) ⇒ dùng thẳng làm thuộc tính
  // 1 dòng / chương
  const chapRow = (c, sub = false, extra = '') => {
    const h = mH(c.id);
    const prog = mDone(h) ? `${icon('check', 'sm')} Đã đọc xong` : h ? `Đang đọc trang ${(h.pos || 0) + 1}/${c.count}` : `${c.count} trang`;
    return `<a class="wrow${sub ? ' wrow-sub' : ''}" href="${esc(webChapHref(c))}">
      ${sub ? '' : `<span class="wcover"><img loading="lazy" src="${esc(mU('/media/web/cover/' + c.id))}" alt="" onerror="this.remove()"></span>`}
      <span class="winfo"><span class="title">${esc(capName(c.title))}</span><span class="sub">${extra}${prog}</span></span>
      ${sub ? '' : favB(c)}
      <button class="wdel" data-wdel="${c.id}" title="Xoá chương này khỏi danh sách">${icon('x', 'sm')}</button>
      ${mPct(h) ? `<span class="aprog" style="width:${mPct(h) * 100}%"></span>` : ''}
    </a>`;
  };
  const groups = webGroupStories(list);
  // Huy hiệu chương mới: bấm ⇒ đọc chương mới CŨ NHẤT chưa đọc (danh sách mới nhất trước)
  const newBadge = (g) => {
    const nw = webNewList(g);
    return nw.length ? `<span class="wnew" data-wnew="${esc(nw[nw.length - 1].u)}" title="${esc('Đọc chương mới: ' + nw[nw.length - 1].t)}">${icon('bell', 'sm')} ${nw.length} chương mới</span> · ` : '';
  };
  // ▾ của truyện = TOÀN BỘ danh sách chương (lấy từ trang gốc, chỉ phần cùng đường dẫn truyện): đã mở ⇒ tiến độ + xoá;
  // chưa mở ⇒ bấm là server tải chương; chương mới tô đỏ
  const kU = (u) => String(u || '').replace(/[?#].*$/, '').replace(/\/$/, '');
  const fullList = (g) => {
    const pre = webStoryPrefix(g);
    if (!pre) return [];
    const mine = (l) => (l || []).filter((x) => kU(x.u).startsWith(pre));
    let best = [];
    for (const c of g) { const l = mine(c.chapters); if (l.length > best.length) best = l; }
    const have = new Set(best.map((x) => kU(x.u)));
    return [...webNewList(g).filter((x) => !have.has(kU(x.u))), ...best];
  };
  const storyHtml = (g) => {
    const list = fullList(g);
    if (g.length === 1 && list.length < 2) return chapRow(g[0], false, newBadge(g));
    const last = g[0]; // chương đọc gần nhất (danh sách đã sắp mới nhất trước)
    const h = mH(last.id);
    const savedBy = new Map(g.map((c) => [kU(c.url), c])), newSet = new Set(webNewList(g).map((x) => kU(x.u)));
    const curT = list.find((x) => kU(x.u) === kU(last.url))?.t || last.title;
    const rows = list.length >= 2
      ? list.map((x) => {
        const c = savedBy.get(kU(x.u));
        if (c) { savedBy.delete(kU(x.u)); return chapRow({ ...c, title: x.t || c.title }, true); }
        return `<a class="wrow wrow-sub${newSet.has(kU(x.u)) ? ' wrow-new' : ''}" href="${esc(webGoHref(x.u))}"><span class="winfo"><span class="title">${esc(x.t)}</span>
          <span class="sub">${newSet.has(kU(x.u)) ? 'Chương mới' : 'Chưa đọc'}</span></span></a>`;
      }).join('') + [...savedBy.values()].map((c) => chapRow(c, true)).join('') // chương đã mở mà không có trong danh sách
      : g.map((c) => chapRow(c, true)).join('');
    const nAll = Math.max(list.length, g.length);
    return `<div class="wgroup">
      <a class="wrow" href="${esc(webChapHref(last))}" title="Đọc tiếp chương gần nhất">
        <span class="wcover"><img loading="lazy" src="${esc(mU('/media/web/cover/' + last.id))}" alt="" onerror="this.remove()"></span>
        <span class="winfo"><span class="title">${esc(capName(g.length > 1 ? webStoryTitle(g) : last.title))}</span>
          <span class="sub">${newBadge(g)}Đang đọc: ${esc(curT)} · ${g.length}/${nAll} chương</span></span>
        ${favB(last)}
        <button class="wtog" data-wtog title="Xem các chương">${icon('chevronUp', 'sm')}</button>
        <button class="wdel" data-wdelg="${g.map((c) => c.id).join(',')}" title="Xoá cả truyện">${icon('x', 'sm')}</button>
        ${mPct(h) ? `<span class="aprog" style="width:${mPct(h) * 100}%"></span>` : ''}
      </a>
      <div class="wsub" hidden>${rows}</div>
    </div>`;
  };
  // Gom truyện theo TRANG WEB: mỗi trang 1 khối, bấm tiêu đề mở / đóng (nhớ theo máy); trang đọc gần nhất trước.
  // Mặc định chỉ mở trang đầu; đang tìm / chỉ 1 trang / có chương mới ⇒ mở
  const siteOf = (c) => String(c.host || '').replace(/^www\./, '') || '?';
  const sites = new Map();
  for (const g of groups) { const s = siteOf(g[0]); if (!sites.has(s)) sites.set(s, []); sites.get(s).push(g); }
  const siteOpen = (s, k, nNew) => (q || sites.size === 1 || nNew ? true : wLs.get('mv-wsite-' + s, k === 0 ? '1' : '0') === '1');
  box.innerHTML = groups.length ? [...sites].map(([s, gs], k) => {
    const n = gs.reduce((a, g) => a + g.length, 0), nNew = gs.reduce((a, g) => a + webNewList(g).length, 0), open = siteOpen(s, k, nNew);
    return `<div class="wsite${open ? ' open' : ''}" data-site="${esc(s)}">
      <button class="wsite-h" data-wsite>${icon('globe', 'sm')}<b>${esc(s)}</b>
        <span class="sub">${gs.length} truyện${n > gs.length ? ` · ${n} chương` : ''}${nNew ? ` · <span class="wnew">${nNew} chương mới</span>` : ''}</span>${icon('chevronUp', 'sm wsite-arr')}</button>
      <div class="wsite-b">${gs.map(storyHtml).join('')}</div>
    </div>`;
  }).join('') + (list.length > 1 && !fav && !q ? `<button class="icon-btn wdel-all" id="webDelAll">${icon('trash')} Xoá tất cả</button>` : '')
    : `<div class="empty">${fav ? 'Chưa có truyện yêu thích nào.' : 'Chưa mở trang nào. Dán link chương truyện ở trên để bắt đầu.'}</div>`;
  const delIds = (ids) => {
    histDel(ids.flatMap((id) => ['m:' + id, 'w:' + id])); // xoá cả mục đồng bộ ⇒ máy khác cũng mất
    return fetch(mU('/media/web/del?' + new URLSearchParams({ ids: ids.join(',') }))).catch(() => {});
  };
  box.onclick = async (e) => {
    const nw = e.target.closest('[data-wnew]');
    if (nw) { e.preventDefault(); e.stopPropagation(); location.hash = webGoHref(nw.dataset.wnew); return; }
    const sh = e.target.closest('[data-wsite]');
    if (sh) { const w = sh.parentElement, on = !w.classList.contains('open'); w.classList.toggle('open', on); wLs.set('mv-wsite-' + w.dataset.site, on ? '1' : '0'); return; }
    const tg = e.target.closest('[data-wtog]');
    if (tg) { e.preventDefault(); e.stopPropagation(); const s = tg.closest('.wgroup').querySelector('.wsub'); s.hidden = !s.hidden; tg.classList.toggle('open', !s.hidden); return; }
    // ✕ trên dòng truyện: xoá cả truyện (mọi chương + tiến độ đọc)
    const dg = e.target.closest('[data-wdelg]');
    if (dg) {
      e.preventDefault(); e.stopPropagation();
      const ids = dg.dataset.wdelg.split(',');
      if (!confirm(`Xoá cả truyện (${ids.length} chương)?`)) return;
      dg.closest('.wgroup').remove();
      await delIds(ids);
      box.querySelectorAll('.wsite').forEach((w) => { if (!w.querySelector('.wrow')) w.remove(); });
      if (!box.querySelector('.wrow')) mRoute();
      return;
    }
    const d = e.target.closest('[data-wdel]');
    if (!d) return;
    e.preventDefault(); e.stopPropagation();
    const g = d.closest('.wgroup');
    d.closest('.wrow').remove();
    await delIds([d.dataset.wdel]);
    box.querySelectorAll('.wsite').forEach((w) => { if (!w.querySelector('.wrow')) w.remove(); });
    if (!box.querySelector('[data-wdel]') || (g && !g.querySelector('.wsub [data-wdel]'))) mRoute();
  };
  const all = $('webDelAll');
  if (all) all.onclick = async () => {
    if (!confirm('Xoá toàn bộ danh sách đã đọc?')) return;
    histDel(list.flatMap((c) => ['m:' + c.id, 'w:' + c.id]));
    await fetch(mU('/media/web/del?all=1')).catch(() => {});
    mRoute();
  };
}

// ---- Gom chương web thành truyện ----
// 2 chương cùng truyện khi: (1) nằm chung danh sách chương lấy từ trang gốc, hoặc (2) cùng đường dẫn truyện.
// Kết quả: [[chương...], ...] — giữ thứ tự danh sách (mới nhất trước).
function webGroupStories(list) {
  const nrm = (u) => String(u || '').replace(/#.*$/, '').replace(/\/$/, '');
  const par = new Map(list.map((c) => [c.id, c.id]));
  const find = (x) => { while (par.get(x) !== x) { par.set(x, par.get(par.get(x))); x = par.get(x); } return x; };
  const join = (a, b) => { a = find(a); b = find(b); if (a !== b) par.set(a, b); };
  const owner = new Map();
  const claim = (key, id) => { if (owner.has(key)) join(id, owner.get(key)); else owner.set(key, id); };
  for (const c of list) {
    for (const u of [c.url, ...(c.chapters || []).map((x) => x.u)]) claim('u:' + nrm(u), c.id);
    // Đường dẫn truyện server suy từ link chương (c.story) đáng tin hơn: "/read-hentai/<truyện>-chapter-N" mà bỏ đoạn cuối
    // thì mọi truyện cùng ra "read-hentai" ⇒ bị gộp (hentai18.net)
    const k = c.story ? c.story.replace(/^https?:\/\//, '').replace(/[-_/]+$/, '') : webStoryKey(c);
    if (k) claim('k:' + k, c.id);
  }
  const map = new Map();
  for (const c of list) { const r = find(c.id); if (!map.has(r)) map.set(r, []); map.get(r).push(c); }
  return [...map.values()];
}
// Chấm đỏ + số chương mới trên nút mode Web (header). Hỏi server lúc có server và mỗi 10 phút
function webNewDot(n) {
  const a = $('webBtn');
  if (!a) return;
  a.classList.toggle('has-new', n > 0);
  a.dataset.new = n > 99 ? '99+' : n || '';
}
function webNewPoll() { if (M.ok) fetch(mU('/media/web/check')).then((r) => r.json()).then((s) => webNewDot(s.n)).catch(() => {}); }
M_READY.then((ok) => ok && setTimeout(webNewPoll, 1500));
setInterval(webNewPoll, 10 * 60e3);
// Đường dẫn chung của truyện: cắt link các chương đã mở tại số chương, lấy phần đầu chung (bỏ link truyện khác ở cột bên)
function webStoryPrefix(g) {
  const cut = (u) => {
    const k = String(u || '').replace(/[?#].*$/, '').replace(/\/$/, '');
    const m = [...k.matchAll(/(?:chap(?:ter)?|chương|chuong|episode|tập|tap)[\s._-]*(\d+(?:\.\d+)?)/gi)].pop()
      || [...k.matchAll(/(?:ep|ch)[\s._-]*(\d+(?:\.\d+)?)/gi)].pop();
    if (!m) return null;
    return k[m.index - 1] === '/' ? k.slice(0, m.index) : k.slice(0, m.index + m[0].length - m[1].length);
  };
  const ps = g.map((c) => cut(c.url)).filter(Boolean);
  if (!ps.length) return null;
  let p = ps[0];
  for (const x of ps) { let i = 0; while (i < p.length && p[i] === x[i]) i++; p = p.slice(0, i); }
  try { return p.length > new URL(g[0].url).origin.length + 3 ? p : null; } catch (e) { return null; }
}
// Chương mới chưa mở của 1 truyện: gộp c.upd.list (server tự kiểm tra) của mọi chương, bỏ chương đã mở
function webNewList(g) {
  const k = (u) => String(u || '').replace(/[?#].*$/, '').replace(/\/$/, '');
  const saved = new Set(g.map((c) => k(c.url))), seen = new Set(), out = [];
  for (const c of g) for (const x of c.upd?.list || []) { const y = k(x.u); if (!saved.has(y) && !seen.has(y)) { seen.add(y); out.push(x); } }
  return out;
}
// Đường dẫn truyện của 1 chương: bỏ đoạn cuối nếu trông như chương; quá chung (vd "/chapter/123") ⇒ không gom
function webStoryKey(c) {
  try {
    const u = new URL(c.url);
    const segs = u.pathname.split('/').filter(Boolean);
    if (segs.length < 2 || !/chap|chuong|chương|chapter|episode|ep\d|ep[-_.]|tap|tập|\d/i.test(segs[segs.length - 1])) return null;
    segs.pop();
    if (segs.length === 1 && /^(chapter|chap|chuong|read|doc|truyen|manga|comic|webcomic|episode|doc-truyen|truyen-tranh|read-hentai)$/i.test(segs[0])) return null;
    return u.host + '/' + segs.join('/');
  } catch (e) { return null; }
}
// Khoá YÊU THÍCH: theo BỘ truyện, không theo chương ⇒ "s:" + host/đường dẫn truyện; không nhận ra ⇒ id chương
// Link chương là chuỗi ngẫu nhiên (91jmd "/manga/51222/VSFWdGFL...") ⇒ đường dẫn truyện server suy từ các chương (c.story)
function webSeriesKey(c) {
  const storyKey = () => (c.story ? 's:' + c.story.replace(/^https?:\/\//, '').replace(/[-_/]+$/, '') : c.id);
  try {
    const u = new URL(c.url);
    const segs = u.pathname.split('/').filter(Boolean);
    const last = (segs.pop() || '').replace(/\.html?$/i, '');
    const slug = last.replace(/[-_.]?(chap|chapter|chuong|chương|episode|ep|tap|tập)[-_.]?\d.*$/i, '');
    if (slug !== last && slug.length >= 3 && !/^\d/.test(slug)) segs.push(slug); // "abc-chap-15" ⇒ "abc"
    else if (slug === last && !/^\d/.test(last)) return storyKey(); // đoạn cuối không giống chương ⇒ không đoán
    if (!segs.length || (segs.length === 1 && /^(chapter|chap|chuong|read|doc|truyen|manga|comic|webcomic|episode|doc-truyen|truyen-tranh|read-hentai)$/i.test(segs[0]))) return storyKey();
    return 's:' + u.host + '/' + segs.join('/');
  } catch (e) { return c.id; }
}
// Tên truyện: phần chung đầu tên các chương (bỏ "Chapter 12"...), không có thì phần chung cuối, cuối cùng tên chương đầu đã cắt số
function webStoryTitle(g) {
  const cut = (s) => s.replace(/[\s\-–—:|·,]*((chap(ter)?|chương|chuong|episode|ep|tập)\.?\s*)?\d*[\s\-–—:|·,]*$/i, '').trim();
  let p = g[0].title;
  for (const c of g) { let i = 0; while (i < p.length && i < c.title.length && p[i] === c.title[i]) i++; p = p.slice(0, i); }
  p = cut(p);
  if (p.length >= 3) return p;
  let s = g[0].title;
  for (const c of g) { let i = 0; while (i < s.length && i < c.title.length && s[s.length - 1 - i] === c.title[c.title.length - 1 - i]) i++; s = s.slice(s.length - i); }
  s = s.replace(/^[^\p{L}\p{N}]+/u, '').trim();
  if (s.length >= 3) return s;
  return cut(g[0].title.replace(/[\s\-–—:|]*(chap(ter)?|chương|chuong|episode|ep|tập)\.?\s*\d+.*$/i, '')) || g[0].host;
}

// =====================================================================
// Lướt web trong app: #/web/browse?u=<link>
// Trang hiện trong khung cách ly (iframe sandbox, không cùng origin với app) qua server /media/px.
// Script server chèn vào trang báo link hiện tại (postMessage 'nav') ⇒ thanh địa chỉ + nút "Đọc & dịch" dùng link đó.
// =====================================================================
let wb = null; // { url, title, stack, token, onMsg }
function webBrowseCleanup() {
  if (wb && wb.onMsg) removeEventListener('message', wb.onMsg);
  wb = null;
  document.documentElement.classList.remove('wb-on');
}
async function renderWebBrowse(params, root) {
  const start = params.get('u') || '';
  document.title = 'Web – Kho Truyện';
  let tk = { t: '' };
  try { tk = await (await fetch(mU('/media/web/pxtoken'))).json(); } catch (e) {}
  if (!location.hash.startsWith('#/web/browse')) return;
  // Cùng trang (vd trang trong khung vừa báo link mới ⇒ replaceState không gây hashchange) ⇒ giữ nguyên khung
  if (wb && wb.url === start && root.contains($('wbFrame'))) return;
  webBrowseCleanup();
  document.documentElement.classList.add('wb-on');
  document.documentElement.style.setProperty('--hh', document.querySelector('header').offsetHeight + 'px');
  wb = { url: start, title: '', stack: [], token: tk.t };
  // Khung đi qua /media/px với mã t (không mang mã khoá chính ?k= — trang lạ chạy script trong khung)
  const px = (u) => `${MAPI}/media/px?${new URLSearchParams({ t: wb.token, u })}`;
  root.innerHTML = `
    <div class="wb">
      <div class="wb-bar">
        <button class="rd-btn" id="wbBack" title="Trang trước">${icon('left')}</button>
        <button class="rd-btn" id="wbReload" title="Tải lại">${icon('refresh')}</button>
        <form id="wbForm" class="wb-url"><input id="wbUrl" type="text" inputmode="url" autocomplete="off" spellcheck="false" value="${esc(start)}"></form>
        <a class="rd-btn" id="wbOrig" href="${esc(start)}" target="_blank" rel="noopener noreferrer" title="Mở trang gốc bằng trình duyệt">${icon('globe')}</a>
        <button class="icon-btn primary" id="wbRead" title="Server tải chương này để đọc + dịch">${icon('bookOpen')} <span>Đọc & dịch</span></button>
      </div>
      <div class="wb-load" id="wbLoad"></div>
      <iframe id="wbFrame" sandbox="allow-scripts allow-forms" referrerpolicy="no-referrer" src="${esc(start ? px(start) : 'about:blank')}"></iframe>
    </div>`;
  const fr = $('wbFrame'), urlIn = $('wbUrl'), load = $('wbLoad'), orig = $('wbOrig');
  const setUrl = (u) => { wb.url = u; if (document.activeElement !== urlIn) urlIn.value = u; orig.href = u || '#'; };
  const nav = (u, push = true, fresh = false) => {
    if (!u) return;
    if (push && wb.url && wb.url !== u) wb.stack.push(wb.url);
    setUrl(u); urlIn.value = u;
    loadStart();
    fr.src = px(u) + (fresh ? '&fresh=1' : ''); // fresh: bỏ qua trang server lưu tạm (nút Tải lại)
  };
  // Thanh tải kiểu trình duyệt: chạy dần tới ~85%, xong thì chạy hết 100% rồi mờ đi
  function loadStart() { load.classList.remove('done'); load.classList.add('on'); }
  function loadDone() { if (!load.classList.contains('on') || load.classList.contains('done')) return; load.classList.add('done'); setTimeout(() => load.classList.contains('done') && load.classList.remove('on', 'done'), 500); }
  fr.addEventListener('load', loadDone);
  if (start) loadStart();
  wb.onMsg = (e) => {
    if (e.source !== fr.contentWindow || !e.data || !wb) return;
    if (e.data.lcpx === 'loading') return loadStart();
    if (e.data.lcpx !== 'nav') return;
    const u = String(e.data.url || '');
    if (u && u !== wb.url) { if (wb.url) wb.stack.push(wb.url); setUrl(u); }
    wb.title = String(e.data.title || '');
    document.title = (wb.title || 'Web') + ' – Kho Truyện';
    // Giữ link hiện tại trên thanh địa chỉ của app (F5 vẫn đúng trang), không tạo thêm mục lịch sử
    history.replaceState(history.state, '', webBrowseHref(wb.url));
    if (e.data.ready) loadDone();
  };
  addEventListener('message', wb.onMsg);
  $('wbForm').onsubmit = (e) => { e.preventDefault(); const u = webNormUrl(urlIn.value); if (u) { nav(u); urlIn.blur(); } };
  $('wbBack').onclick = () => { const u = wb.stack.pop(); if (u) nav(u, false); else if (inApp > 0) history.back(); else location.hash = '#/web'; };
  $('wbReload').onclick = () => nav(wb.url, false, true);
  $('wbRead').onclick = () => { if (/^https?:/i.test(wb.url) && !webIsSearch(wb.url)) location.hash = webGoHref(wb.url); };
  if (!start) urlIn.focus();
}

// =====================================================================
// Mở 1 trang chương: server tải HTML, lấy ảnh ⇒ chuyển sang trình đọc
// =====================================================================
async function webGo(params, root) {
  const u = params.get('u') || '';
  document.title = 'Web – Kho Truyện';
  root.innerHTML = `<div class="empty"><div class="spinner"></div>Đang mở trang…<br><small class="sub">${esc(u)}</small><br><small>Server đang tải trang và lấy ảnh truyện, có thể mất vài giây.</small></div>`;
  const want = location.hash;
  let r = null, msg = '';
  try { r = await fetch(mU('/media/web/open?' + new URLSearchParams({ u }))); } catch (e) { msg = e.message; }
  if (location.hash !== want) return;
  if (!r || !r.ok) {
    if (r) { try { msg = (await r.json()).error; } catch (e) { msg = 'HTTP ' + r.status; } }
    root.innerHTML = `<div class="empty">Không mở được trang này<br><small class="sub">${esc(msg || '')}</small><br><br>
      <a class="icon-btn" href="${esc(u)}" target="_blank" rel="noopener noreferrer">${icon('globe')} Mở trang gốc</a>
      <a class="icon-btn" href="${esc(webBrowseHref(u))}">Lướt trong app</a> <a class="icon-btn" href="#/web">Về trang Web</a></div>`;
    return;
  }
  const c = await r.json();
  location.replace('#/web/view/' + c.id); // thay mục "đang mở" ⇒ Back không quay lại trang chờ
}

// Trình đọc chương web = trình đọc ảnh (ireader.js irOpen) với nguồn ảnh /media/web/img
async function webView(id, params, root) {
  if (ir && ir.web && ir.b.id === id && root.contains($('rd'))) return irOpen(null, id, params, root, ir.web);
  root.innerHTML = '<div class="empty"><div class="spinner"></div>Đang mở...</div>';
  const want = location.hash;
  let c = null;
  try { const r = await fetch(mU('/media/web/chapter/' + id)); if (r.ok) c = await r.json(); } catch (e) {}
  if (location.hash !== want) return;
  // server này chưa có chương (đọc ở máy / server khác, đồng bộ qua hist) ⇒ mở lại theo link
  const syn = !c && histGet('w:' + id);
  if (syn && syn.u) { location.replace(webGoHref(syn.u)); return; }
  if (c) webRemember(c);
  if (!c) { root.innerHTML = '<div class="empty">Không tìm thấy chương (server khác máy / đã xoá).<br><br><a class="icon-btn" href="#/web">Về trang Web</a></div>'; return; }
  const nrm = (u) => String(u || '').replace(/#.*$/, '').replace(/\/$/, '');
  const chapters = Array.isArray(c.chapters) && c.chapters.length > 1
    ? c.chapters.map((x) => ({ t: x.t, href: webGoHref(x.u), cur: nrm(x.u) === nrm(c.url) })) : [];
  const web = {
    b: { id, title: capName(c.title), src: 'web', f: c.host, page: c.url, favKey: webSeriesKey(c) },
    files: c.pages,
    prevB: c.prev ? { href: webGoHref(c.prev), title: 'Chương trước' } : null,
    nextB: c.next ? { href: webGoHref(c.next), title: 'Chương sau' } : null,
    chapters,
  };
  return irOpen(null, id, params, root, web);
}
