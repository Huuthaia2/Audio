// Màn danh sách (#/) + màn lịch sử (#/history) — hiển thị theo phần Audio của Local Cinema.
// Danh sách: Đang nghe dở · Nguồn (thư mục cấp 1) · Tag (thể loại) · danh sách chia trang.
// Nguồn: 1-Text Mp3, 2-truyencogiaothao, alicesw (phần đầu uid).
// Tag của truyện = thể loại (story.category) + tag trên trang nguồn (story.tags). Chọn NHIỀU tag ⇒ truyện phải có ĐỦ.

const PER_PAGE = 50;
let allStories = [];
let byUid = new Map();
let sortedByName = [], sortedBySize = [], sortedByNew = [], sortedByOld = [], sortedByViews = [], sortedByFavs = [], sortedByRating = []; // sắp sẵn 1 lần lúc tải (chiều mặc định); đảo chiều = reverse mảng ⇒ không phải sắp lại mỗi lần gõ
let filtered = [];
let lib = { srcs: [], cats: [], tags: [], sort: 'new', rev: false, page: 1, hideDone: false, dup: '', q: '' }; // mặc định Mới nhất; rev = đảo chiều sắp xếp (bấm chip đang chọn lần nữa)
let showAllTags = false;           // "Xem tất cả tag": mặc định chỉ 2 dòng
let showAllCats = false;           // "Xem tất cả danh mục" (fsnovel): mặc định chỉ 2 dòng như Tag
const SKIP_TAGS = new Set(['R-18', 'Tiếng Trung']); // không phải thể loại (anh Thai chốt 2026-11-25)
let libScroll = 0;
let libReady = false;
// Truyện trùng (trung.json do build_trung.py tính sẵn): {uid: [[uid_trùng, %], ...]} ⇒ hàng truyện có nút "Bản trùng"
// như nút Tóm tắt (anh Thai chốt 2026-12-14). Tải không chặn danh sách; tải xong vẽ lại trang đang xem.
let trungMap = {};
// Chỉ tải khi danh sách truyện đã tải (2026-12-26): mở Video / Hình ảnh khỏi kéo ~300 KB này
const TRUNG_P = new Promise((ok) => onStoriesLoaded(() => ok(fetch('trung.json').then((r) => (r.ok ? r.json() : {})).catch(() => ({})))));
TRUNG_P.then((d) => { trungMap = d; if (libReady) (lib.dup ? applyFilter(false) : renderPage()); });
// Lọc "Có trùng / Không trùng" (độc lập với Nguồn / Tag — anh Thai chốt 2026-12-14)
const dupOk = (s) => !lib.dup || (lib.dup === 'yes') === !!trungMap[s.uid]?.length;

function removeAccents(str) {
  if (!str) return '';
  return str.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase();
}

async function ensureStories() {
  if (libReady) return true;
  try { allStories = await STORIES; } catch (e) {
    $('loading').innerHTML = 'Không tải được danh sách truyện. Hãy đảm bảo file stories.json tồn tại!';
    return false;
  }
  byUid = new Map(allStories.map((s) => [s.uid, s]));
  // Tên + tên file + tag đã bỏ dấu tính sẵn 1 lần (trước đây mỗi lần gõ tìm bỏ dấu lại cả 4512 truyện)
  for (const s of allStories) {
    s._q = removeAccents(s.title) + '|' + removeAccents(s.file) + (s.tags ? '|' + removeAccents(s.tags.join('|')) : '') + (s.author ? '|' + removeAccents(s.author) : '');
    s._tags = new Set([s.category, ...(s.tags || [])].filter((t) => t && !SKIP_TAGS.has(t)));
  }
  sortedByName = [...allStories].sort((a, b) => a.title.localeCompare(b.title, 'vi'));
  sortedBySize = [...allStories].sort((a, b) => b.size - a.size);
  // Mới cập nhật: theo t (ngày chương mới nhất) giảm dần, truyện không có ngày xếp cuối; cùng ngày giữ thứ tự tên
  sortedByNew = [...sortedByName].sort((a, b) => (b.t || '').localeCompare(a.t || ''));
  // Cũ nhất (đảo chiều của Mới nhất): ngày TĂNG dần, nhưng truyện không có ngày vẫn xếp CUỐI (không reverse mảng trên
  // vì reverse sẽ đẩy nhóm không-ngày lên đầu). Cùng ngày giữ thứ tự tên.
  sortedByOld = [...sortedByName].sort((a, b) => (a.t ? 0 : 1) - (b.t ? 0 : 1) || (a.t || '').localeCompare(b.t || ''));
  // Đọc nhiều: theo v (lượt đọc trên trang gốc: fsnovel, alicesw) giảm dần; truyện không có v xếp sau theo tên
  sortedByViews = [...sortedByName].sort((a, b) => (b.v || 0) - (a.v || 0));
  // Yêu thích: theo f (lượt thích / cất tủ trên trang gốc, hiện có alicesw) giảm dần
  sortedByFavs = [...sortedByName].sort((a, b) => (b.f || 0) - (a.f || 0));
  // Đánh giá cao: r = điểm sao, rc = số người đánh giá (truyencogiaothao). Ít người chấm ⇒ kéo về điểm trung bình chung
  // (trung bình Bayes, như C người chấm thêm mức trung bình) ⇒ 1 người chấm 5★ không vượt truyện 20 người chấm 4,5★
  const rated = allStories.filter((s) => s.rc);
  const rMean = rated.reduce((n, s) => n + s.r * s.rc, 0) / (rated.reduce((n, s) => n + s.rc, 0) || 1), C = 5;
  for (const s of rated) s._rs = (s.r * s.rc + rMean * C) / (s.rc + C);
  sortedByRating = [...sortedByName].sort((a, b) => (b._rs || 0) - (a._rs || 0));
  restoreLibState();
  libReady = true;
  return true;
}

// index.html loadStories: bản mới của stories.json khác bản đã hiện ⇒ thay tại chỗ, giữ bộ lọc / sắp xếp / trang đang xem
async function onStoriesFresh(list) {
  histMoveFrom(list);
  if (!libReady) return;
  const keep = lib;
  libReady = false;
  await ensureStories();
  lib = keep;
  if (!$('libView').hidden) applyFilter(false);
  else $('storyList').innerHTML = ''; // libShow thấy trống ⇒ vẽ lại khi quay về danh sách
}

// ---- Nhớ trạng thái (tải lại trang / mở lại tab vẫn đúng chỗ) ----
function saveLibState() {
  sessionStorage.setItem('libraryState', JSON.stringify({ ...lib, scroll: libScroll }));
}
function restoreLibState() {
  try {
    const st = JSON.parse(sessionStorage.getItem('libraryState'));
    if (!st) return;
    const old = st.tag || st.cat; // bản cũ chỉ lọc 1 tag (chuỗi)
    // Sắp xếp KHÔNG khôi phục từ bộ nhớ: mỗi lần mở / tải lại trang luôn về mặc định "Mới nhất" (anh Thai chốt 2026-11-30).
    // Đổi sort trong phiên rồi back từ trang truyện vẫn giữ — vì lúc đó dùng lib trong RAM, không chạy lại hàm này.
    lib = { srcs: Array.isArray(st.srcs) ? st.srcs : st.src && st.src !== 'all' ? [st.src] : [], cats: Array.isArray(st.cats) ? st.cats : [], tags: Array.isArray(st.tags) ? capTags(st.tags) : old && old !== 'all' ? [old] : [],
      sort: 'new', rev: false, page: st.page || 1, hideDone: !!st.hideDone, dup: st.dup || '', q: st.q ?? st.search ?? '' };
    $('searchInput').value = lib.q;
    libScroll = st.scroll || 0;
  } catch (e) {}
}

// Gọi mỗi lần hiện màn danh sách
async function libShow() {
  const first = !libReady;
  if (!(await ensureStories())) return;
  if (first || !$('storyList').children.length) applyFilter(false);
  else libRefresh();
  clampTags();
  restoreScroll(libScroll);
}
// Khôi phục chỗ cuộn khi quay về danh sách (back từ trang truyện). Trước đây chỉ 1 requestAnimationFrame ⇒ chạy trước khi
// danh sách vừa hiện lại kịp dàn layout ⇒ scrollTo bị kẹp về 0 (điện thoại gần như luôn hỏng). Giờ thử lại vài khung hình
// tới khi cuộn đúng chỗ, dừng ngay khi tới nơi hoặc khi người dùng tự cuộn.
function restoreScroll(y) {
  if (!y) return;
  let tries = 0, last = -1;
  const step = () => {
    if (last >= 0 && Math.abs(window.scrollY - last) > 2) return;   // người dùng tự cuộn ⇒ thôi, không giật lại
    window.scrollTo(0, y);
    last = window.scrollY;
    if (Math.abs(last - y) > 2 && tries++ < 20) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function libLeave() { libScroll = window.scrollY; saveLibState(); }
// Lịch sử đổi (nghe tiếp, đồng bộ từ máy khác) ⇒ vẽ lại, giữ nguyên trang + chỗ cuộn
function libRefresh() {
  if (!libReady) return;
  if (lib.hideDone) { applyFilter(false); return; }
  renderResume();
  renderPage();
}

// ---- Nguồn + Tag ----
// Danh mục (anh Thai chốt 2026-12-05): chỉ hiện khi CHỈ chọn nguồn fsnovel — đúng chuyên mục trên menu trang fsnovel.com
// (dòng "Nhãn" lúc tải, TAG_VI trong update_fsnovel.py, nằm trong story.tags), KHÔNG phải thư mục tool tự chia (story.category).
// Key = tên tag trong dữ liệu, value = nhãn hiện ra theo menu trang. Menu trước, chuyên mục phụ sau (theo số truyện).
// Chọn nhiều danh mục ⇒ truyện phải thuộc ĐỦ các danh mục đã chọn, giống Tag (anh Thai chốt 2026-12-05); không chọn = tất cả.
const CAT_SRC = 'fsnovel';
const CAT_MENU = { 'Loạn luân': 'Loạn luân', 'Nhân thê': 'Phụ nữ đã kết hôn', 'Cổ điển': 'Văn học cổ điển', 'Minh tinh': 'Người nổi tiếng',
  'Thầy trò': 'Giáo viên và học sinh', 'Bạo lực': 'Bạo lực và lạm dụng', 'Võ hiệp': 'Khiêu dâm võ thuật', 'Đô thị': 'Cuộc sống đô thị',
  'Khác lạ': 'Tác phẩm thay thế' };
const CAT_SUB = ['Quần giao', 'Cắm sừng', 'Công sở', 'Trải nghiệm', 'Phơi bày', 'Đổi vợ', 'Võ hiệp huyền huyễn', 'Biên tập đề cử', 'Tây Phương Văn Học'];
const catOn = () => lib.srcs.length === 1 && lib.srcs[0] === CAT_SRC;
const srcOk = (s) => (!lib.srcs.length || lib.srcs.includes(sourceOf(s))) && (!lib.cats.length || lib.cats.every((c) => s._tags.has(c)));
function renderFilters() {
  const srcCount = {};
  allStories.forEach((s) => srcCount[sourceOf(s)] = (srcCount[sourceOf(s)] || 0) + 1);
  const ORDER = ['Text Mp3', 'truyencogiaothao', 'alicesw', 'fsnovel', 'langyou', '18av', 'doctruyen14', '18mh']; // nguồn mới thêm xếp sau
  const rank = (k) => (ORDER.includes(k) ? ORDER.indexOf(k) : ORDER.length);
  const srcs = Object.keys(srcCount).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
  $('srcHead').textContent = `Nguồn (${srcs.length})`;
  // Nguồn = ô tích chọn gọn (anh Thai chốt 2026-11-27): tích nhiều nguồn ⇒ truyện thuộc 1 trong các nguồn đã tích; không tích = tất cả
  lib.srcs = lib.srcs.filter((k) => srcCount[k]);
  $('srcList').innerHTML = `<button class="src-ck${lib.srcs.length ? '' : ' on'}" data-src="all"><span class="box">${icon('check')}</span>Tất cả<small>${allStories.length}</small></button>`
    + srcs.map((k) => `<button class="src-ck${lib.srcs.includes(k) ? ' on' : ''}" data-src="${esc(k)}"><span class="box">${icon('check')}</span>${esc(capName(k))}<small>${srcCount[k]}</small></button>`).join('');

  const on = catOn();
  $('catSec').hidden = !on;
  if (!on) { lib.cats = []; return; }
  // Số trên chip = số truyện có thêm danh mục đó trong số truyện đang có ĐỦ các danh mục đã chọn (chọn thêm là thu hẹp, như Tag)
  const countCats = () => {
    const m = new Map();
    for (const s of allStories) if (sourceOf(s) === CAT_SRC && lib.cats.every((c) => s._tags.has(c))) {
      for (const c of s._tags) if (c in CAT_MENU || CAT_SUB.includes(c)) m.set(c, (m.get(c) || 0) + 1);
    }
    return m;
  };
  let catCount = countCats();
  // Danh mục nhớ từ lần trước không còn truyện chung (dữ liệu đổi) ⇒ bỏ chọn, đếm lại
  if (lib.cats.some((c) => !catCount.has(c))) { lib.cats = []; catCount = countCats(); }
  const menu = Object.keys(CAT_MENU), rk = (c) => { const i = menu.indexOf(c); return i < 0 ? 99 : i; };
  const cats = [...catCount].sort((a, b) => rk(a[0]) - rk(b[0]) || b[1] - a[1]);
  // Hiện giống khu Tag (anh Thai chốt 2026-12-05): chip, ô tìm, thu gọn 2 dòng; danh mục đã chọn lên đầu (bấm lại để bỏ)
  const label = (c) => CAT_MENU[c] || c;
  const cq = removeAccents($('catSearch').value.trim());
  const rest = cats.filter(([c]) => !lib.cats.includes(c));
  const shown = cq ? rest.filter(([c]) => removeAccents(label(c)).includes(cq)) : rest;
  const box = $('catList');
  $('catHead').textContent = `Danh mục (${cats.length})`;
  box.classList.toggle('open', showAllCats || !!cq);
  box.innerHTML = `<button class="tag${lib.cats.length ? '' : ' on'}" data-cat="all">Tất cả <small>${srcCount[CAT_SRC]}</small></button>`
    + lib.cats.map((c) => `<button class="tag on" data-cat="${esc(c)}" title="Bỏ danh mục này">${esc(label(c))} <small>${catCount.get(c)}</small> ${icon('x', 'sm')}</button>`).join('')
    + shown.map(([c, n]) => `<button class="tag" data-cat="${esc(c)}">${esc(label(c))} <small>${n}</small></button>`).join('')
    + (cq && !shown.length ? '<span class="tag-none">Không có danh mục nào khớp</span>' : '');
  catRest = rest.length;
  $('catMore').innerHTML = showAllCats ? `Thu gọn ${icon('chevronUp', 'sm')}` : `Xem tất cả danh mục (${rest.length}) ${icon('right', 'sm')}`;
}

// Khu Tag (anh Thai chốt 2026-11-25): tối đa 2 DÒNG — "Tất cả", tag đang chọn (bấm lại để bỏ), rồi tag nhiều truyện nhất.
// Số trên tag = số truyện trong KẾT QUẢ ĐANG LỌC (chọn thêm tag là thu hẹp dần). "Xem tất cả tag" / gõ ô tìm tag ⇒ mở hết.
function renderTags(baseCount) {
  const count = new Map();
  for (const s of filtered) for (const t of s._tags) count.set(t, (count.get(t) || 0) + 1);
  const tq = removeAccents($('tagSearch').value.trim());
  // Tag trạng thái nguồn (alicesw) luôn đứng đầu, sau đó theo số truyện (anh Thai chốt 2026-11-29)
  const PIN = ['Không tìm thấy', 'Mất nguồn'], pin = (t) => { const i = PIN.indexOf(t); return i < 0 ? 99 : i; };
  const rest = [...count].filter(([t]) => !lib.tags.includes(t)).sort((a, b) => pin(a[0]) - pin(b[0]) || b[1] - a[1]);
  const open = showAllTags || !!tq;
  // Thu gọn: chỉ vẽ ~80 tag đầu (2 dòng không chứa nổi hơn), mở ra mới vẽ hết
  const shown = tq ? rest.filter(([t]) => removeAccents(t).includes(tq)) : open ? rest : rest.slice(0, 80);
  const box = $('tagList');
  $('tagHead').textContent = `Tag (${count.size})`;
  box.classList.toggle('open', open);
  box.innerHTML = `<button class="tag${lib.tags.length ? '' : ' on'}" data-tag="all">Tất cả <small>${baseCount}</small></button>`
    + lib.tags.map((t) => `<button class="tag on" data-tag="${esc(t)}" title="Bỏ tag này">${esc(t)} <small>${count.get(t) || 0}</small> ${icon('x', 'sm')}</button>`).join('')
    + shown.map(([t, n]) => `<button class="tag" data-tag="${esc(t)}">${esc(t)} <small>${n}</small></button>`).join('')
    + (tq && !shown.length ? '<span class="tag-none">Không có tag nào khớp</span>' : '');
  tagRest = rest.length;
  $('tagMore').innerHTML = showAllTags ? `Thu gọn ${icon('chevronUp', 'sm')}` : `Xem tất cả tag (${rest.length}) ${icon('right', 'sm')}`;
  clampTags();
}

// Cắt khu Tag còn 2 dòng: đo vị trí thật của chip (đúng ở mọi cỡ chữ / màn hình). Gọi lại khi hiện màn danh sách / đổi cỡ
// cửa sổ (lúc màn đang ẩn không đo được). Điện thoại = lưới 2 hàng vuốt ngang ⇒ bỏ qua.
let tagRest = 0, catRest = 0;
function clampTags() {
  clampChips($('tagList'), $('tagMore'), $('tagSearch'), showAllTags, tagRest, 'tag');
  if (!$('catSec').hidden) clampChips($('catList'), $('catMore'), $('catSearch'), showAllCats, catRest, 'cat');
}
// Dùng chung cho khu Tag + Danh mục. key = tên data-* của chip (data-tag / data-cat)
function clampChips(box, more, search, showAll, restN, key) {
  if ($('libView').hidden || !box.children.length) return;
  const chips = [...box.children];
  chips.forEach((c) => { c.hidden = false; });
  const open = box.classList.contains('open');
  let visible = chips.filter((c) => c.dataset[key] && c.dataset[key] !== 'all' && !c.classList.contains('on')).length;
  if (!open && getComputedStyle(box).display !== 'grid') {
    const rows = [...new Set(chips.map((c) => c.offsetTop))].sort((x, y) => x - y);
    if (rows.length > 2) {
      visible = 0;
      for (const c of chips) {
        if (c.offsetTop > rows[1]) c.hidden = true;
        else if (c.dataset[key] !== 'all' && !c.classList.contains('on')) visible++;
      }
    }
  }
  more.hidden = !!search.value.trim() || (!showAll && visible >= restN);
}
let clampTimer;
window.addEventListener('resize', () => { clearTimeout(clampTimer); clampTimer = setTimeout(clampTags, 150); });

function applyFilter(resetPage = true) {
  if (resetPage) lib.page = 1;
  renderFilters();
  // Chip sắp xếp theo dữ liệu trang gốc chỉ hiện khi nguồn đang chọn có dữ liệu đó (ngày t, lượt đọc v, lượt thích f, đánh giá rc);
  // sort đang chọn bị ẩn ⇒ về "Mới nhất" (hoặc "Tên A-Z" nếu nguồn không có ngày)
  const SORT_KEY = { new: 't', views: 'v', favs: 'f', rating: 'rc' }, has = {};
  for (const st of allStories) if (srcOk(st)) for (const k in SORT_KEY) if (st[SORT_KEY[k]]) has[k] = true;
  document.querySelectorAll('#sortChips .chip').forEach((b) => { b.hidden = b.dataset.sort in SORT_KEY && !has[b.dataset.sort]; });
  if (lib.sort in SORT_KEY && !has[lib.sort]) { lib.sort = has.new ? 'new' : 'name'; lib.rev = false; }
  const q = lib.q, words = qWords(q), fd = qFind(q);
  if (q && !fd && typeof mFind === 'function') mFind(q).then((d) => { if (d && lib.q === q) applyFilter(false); });
  let sorted;
  if (lib.sort === 'new' && lib.rev) {
    sorted = sortedByOld;                        // Cũ nhất: ngày tăng dần, truyện không có ngày xuống cuối (không reverse)
  } else {
    sorted = { size: sortedBySize, new: sortedByNew, views: sortedByViews, favs: sortedByFavs, rating: sortedByRating }[lib.sort] || sortedByName;
    if (lib.rev) sorted = [...sorted].reverse();  // bấm chip đang chọn lần nữa ⇒ đảo chiều
  }
  const base = sorted.filter((s) => srcOk(s)
    && (!lib.hideDone || !histGet(s.uid)?.done)
    && dupOk(s)
    && qMatch(s, words, fd));
  filtered = lib.tags.length ? base.filter((s) => lib.tags.every((t) => s._tags.has(t))) : base;
  $('findTabs').innerHTML = typeof mFindTabs === 'function' ? mFindTabs(q, 'story', filtered.length) : '';
  renderTags(base.length);

  document.querySelectorAll('#sortChips .chip').forEach((b) => {
    const on = b.dataset.sort === lib.sort;
    b.classList.toggle('on', on);
    b.textContent = on && lib.rev ? b.dataset.rev : b.dataset.fwd;   // nhãn theo chiều; chip khác luôn hiện chiều mặc định
  });
  $('hideDone').checked = lib.hideDone;
  $('dupFilter').value = lib.dup;
  const parts = [lib.srcs.map(capName).join(', '), lib.cats.map((c) => CAT_MENU[c] || c).join(' + '), lib.tags.join(' + ')].filter(Boolean);
  $('viewTitle').textContent = q ? `Kết quả: “${q}”` : (parts.join(' · ') || 'Tất cả truyện');
  $('viewCount').textContent = `${filtered.length} truyện`;
  $('statsText').textContent = `${allStories.length} truyện`;
  $('loading').style.display = 'none';
  renderResume();
  renderPage();
  saveLibState();
}

// Hàng truyện kiểu hàng audio Local Cinema:
// [ô bìa: 🎧 · rê chuột ▶ · đang phát 3 vạch] Tên / 📁 tag · đang nghe chương X   [Tóm tắt ⧉ ♡ / N chương · số tiếng]  ── thanh tiến độ
// Cột phải (.aright, anh Thai 2026-12-24): 3 nút nhỏ ở trên, số chương + số tiếng ngay dưới, canh phải ⇒ luôn ở 1 chỗ, không trôi
// theo độ dài tên / tag
function rowHtml(s, extraSub = '') {
  const chapters = storyChapters(s);
  const h = histGet(s.uid);
  const pct = histPct(h, chapters) * 100;
  const chW = s.audio ? 'tập' : 'chương'; // truyện audio (book18): mỗi chương là 1 tập
  const info = h && !h.done ? hposText(s, h) : '';
  return `<div class="arow" data-uid="${esc(s.uid)}" data-mode="${s.has_raw ? 'raw' : 'sum'}">
    <button class="acover" style="--h:${coverHue(s)}" aria-label="Phát">${icon('headphones', 'ic-idle')}${icon('play', 'fill ic-play')}${icon('pause', 'fill ic-pause')}<span class="eq"><i></i><i></i><i></i></span></button>
    <div class="ainfo">
      <div class="title"><span class="tt" data-full="${esc(s.title)}">${esc(s.title)}</span>${newTag(s)}</div>
      <div class="sub">${extraSub || `${icon('folder', 'sm')} ${esc(rowTags(s))}<span class="hpos">${info ? ' · ' + info : ''}</span>`}</div>
    </div>
    <div class="aright">
      <div class="aact">${s.has_sum ? `<button class="abadge" data-sum="${esc(s.uid)}" title="Xem tóm tắt">${icon('fileText', 'sm')}<span>Tóm tắt</span></button>` : ''}${trungMap[s.uid]?.length ? `<button class="abadge" data-dup="${esc(s.uid)}" title="Xem truyện trùng">${icon('copy', 'sm')}<span>Trùng ${trungMap[s.uid].length}</span></button>` : ''}${favBtnHtml(s.uid, 'inline')}</div>
      <div class="astat"><span class="apart">${Math.max(1, chapters)} ${chW}</span><span>${fmtListen(s.size)}</span></div>
    </div>
    <span class="aprog" style="width:${pct}%"></span>
  </div>`;
}
// "đang nghe chương 6 · 17%" — % lấy cùng nguồn với thanh đáy (histPct)
const hposText = (s, h) => `đang nghe ${s.audio ? 'tập' : 'chương'} ${(h.ch || 0) + 1}${h.n ? ` · ${Math.round(histPct(h, storyChapters(s) || 1) * 100)}%` : ''}`;

// 📁 trên hàng: truyện có nhiều tag ⇒ tag cụ thể lần lượt tới khi đủ ROW_TAG_MAX ký tự (anh Thai 2026-12-24: giới hạn theo số
// ký tự thay vì cố định 2 tag — tag ngắn hiện được 3–4 cái, tag dài 1 cái); truyện chỉ có thể loại ⇒ thể loại.
// Tag nguồn bẩn (doctruyen14: "Ngoaitinh" có ngoặc kép, "Dâm đãng...", ")(sex thú") ⇒ bỏ dấu câu thừa ở 2 đầu khi hiện.
const ROW_TAG_MAX = 30;
const tagTidy = (t) => String(t || '').replace(/^[\s"'“”‘’()[\].,:;!?-]+|[\s"'“”‘’()[\].,:;!?-]+$/g, '').replace(/\s+/g, ' ');
function rowTags(s) {
  const raw = !s.tags || s.tags.length < 2 ? [s.category] : s.tags.filter((t) => t !== 'Mẹ con' && !SKIP_TAGS.has(t));
  const list = [...new Set(raw.map(tagTidy).filter(Boolean).map(capName))];
  if (!list.length) return capName(tagTidy(s.category) || s.category);
  const out = [];
  let n = 0;
  for (const t of list) {
    const add = (out.length ? 2 : 0) + t.length;   // 2 = ", "
    if (out.length && n + add > ROW_TAG_MAX) break;
    out.push(t);
    n += add;
  }
  if (out[0].length > ROW_TAG_MAX) out[0] = out[0].slice(0, ROW_TAG_MAX - 1).trimEnd() + '…';
  return out.join(', ');
}

// Bấm tag trên trang truyện ⇒ về danh sách, lọc đúng nguồn + tag đó; q = chữ tìm sẵn (bấm tác giả ⇒ tên tác giả)
function libFilterTag(src, tag, q = '') {
  lib.srcs = src && src !== 'all' ? [src] : []; lib.cats = []; lib.tags = tag ? [tag] : []; lib.page = 1;
  lib.q = q; $('searchInput').value = q; $('tagSearch').value = ''; $('catSearch').value = '';
  libScroll = 0;
  saveLibState();
  if (libReady) applyFilter();
  location.hash = '#/';
  setTimeout(() => { $('viewTitle').scrollIntoView({ block: 'start' }); window.scrollBy(0, -70); }, 50);
}

// Nút ♡ yêu thích (đồng bộ qua history.js). inline = trên hàng; icon-btn = trên trang truyện
function favBtnHtml(uid, cls, label = '') {
  return `<button class="fav ${cls}${favOn(uid) ? ' on' : ''}" data-fav="${esc(uid)}" title="Yêu thích"><span class="heart">${icon('heart')}</span>${label}</button>`;
}
// Bấm ♡ ở bất kỳ đâu ⇒ đổi mọi nút ♡ của truyện đó trên màn hình
function onFavClick(b) {
  const on = favToggle(b.dataset.fav);
  document.querySelectorAll(`.fav[data-fav="${CSS.escape(b.dataset.fav)}"]`).forEach((x) => x.classList.toggle('on', on));
  showToast(on ? 'Đã thêm vào Yêu thích' : 'Đã bỏ khỏi Yêu thích');
}

// ---- Chia trang (pager Local Cinema: ‹ 1 … 4 5 [6] 7 8 … 90 › + ô nhảy trang) ----
function pagerHtml(p, pages) {
  if (pages <= 1) return '';
  const nums = [...new Set([1, p - 2, p - 1, p, p + 1, p + 2, pages])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  let html = `<button data-page="${p - 1}"${p === 1 ? ' disabled' : ''} title="Trang trước">${icon('left', 'sm')}</button>`;
  nums.forEach((n, i) => {
    if (i && n - nums[i - 1] > 1) html += '<span class="gap">…</span>';
    html += `<button data-page="${n}"${n === p ? ' class="active"' : ''}>${n}</button>`;
  });
  html += `<button data-page="${p + 1}"${p === pages ? ' disabled' : ''} title="Trang sau">${icon('right', 'sm')}</button>`;
  html += `<form class="pager-jump"><input type="number" min="1" max="${pages}" placeholder="${p}/${pages}" aria-label="Tới trang"><button title="Tới trang">${icon('arrowRight', 'sm')}</button></form>`;
  return html;
}

function renderPage() {
  const pages = Math.max(1, Math.ceil(filtered.length / PER_PAGE));
  lib.page = Math.min(Math.max(1, lib.page), pages);
  const start = (lib.page - 1) * PER_PAGE;
  $('storyList').innerHTML = filtered.length
    ? filtered.slice(start, start + PER_PAGE).map((s) => rowHtml(s)).join('')
    : '<div class="empty">Không tìm thấy truyện nào</div>';
  $('pager').innerHTML = pagerHtml(lib.page, pages);
  libMarkPlaying();
}

function goPage(n) {
  lib.page = n;
  renderPage();
  saveLibState();
  $('viewTitle').scrollIntoView({ block: 'start' });
  window.scrollBy(0, -70);
}

// "Đang nghe dở" (như Local Cinema): tối đa 5 truyện chưa nghe xong, mới nghe gần nhất lên đầu; "Xem tất cả" ⇒ Lịch sử
function renderResume() {
  if (!libReady) return;
  // Chọn Nguồn / Tag ⇒ vẫn hiện, chỉ lọc theo nguồn / tag đó (như "Đang nghe dở" trong thư mục của Local Cinema)
  const inView = (s) => srcOk(s) && lib.tags.every((t) => s._tags.has(t));
  const items = histList().filter(([uid, h]) => !h.done && byUid.has(uid) && inView(byUid.get(uid))).slice(0, 3);
  $('resumeList').innerHTML = items.map(([uid]) => rowHtml(byUid.get(uid))).join('');
  $('resumeSec').hidden = !items.length || !!lib.q;
}

// Truyện đang nghe (reader.js gọi khi đổi trạng thái): tô hàng + ô bìa 3 vạch nhảy
function libMarkPlaying() {
  const uid = typeof player !== 'undefined' && player ? player.story.uid : '';
  document.querySelectorAll('#libView .arow[data-uid], #histView .arow[data-uid]').forEach((r) => r.classList.toggle('cur', r.dataset.uid === uid));
  // Hàng của truyện đang nghe: chương / % / vạch tiến độ chạy theo, không vẽ lại cả danh sách
  const h = uid && histGet(uid);
  if (!h || h.done) return;
  document.querySelectorAll('#libView .arow.cur, #histView .arow.cur').forEach((r) => {
    const s = player.story, p = r.querySelector('.hpos'), t = (r.closest('.hcard') ? '' : ' · ') + hposText(s, h);
    if (p && p.textContent !== t) p.textContent = t;
    const bar = r.querySelector('.aprog');
    if (bar) bar.style.width = histPct(h, storyChapters(s)) * 100 + '%';
  });
}

// =====================================================================
// Trang lịch sử — #/history?tab=all|partial|done&page=  (nhóm theo ngày như Local Cinema)
// =====================================================================
const HIST_TABS = { all: 'Tất cả', partial: 'Đang nghe dở', done: 'Đã nghe xong' };

function dayLabel(ms) {
  const d = new Date(ms); d.setHours(0, 0, 0, 0);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((today - d) / 864e5);
  if (diff === 0) return 'Hôm nay';
  if (diff === 1) return 'Hôm qua';
  return d.toLocaleDateString('vi-VN', { weekday: 'long', day: '2-digit', month: '2-digit', year: 'numeric' });
}

async function renderHistory(params, keep = false) { // keep = vẽ lại tại chỗ (máy khác vừa đồng bộ), không cuộn về đầu
  if (!(await ensureStories())) return;
  document.title = 'Lịch sử nghe – Kho Truyện';
  const tab = HIST_TABS[params.get('tab')] ? params.get('tab') : 'all';
  let list = histList().filter(([uid]) => byUid.has(uid));
  const total = list.length;
  if (tab === 'partial') list = list.filter(([, h]) => !h.done);
  if (tab === 'done') list = list.filter(([, h]) => h.done);
  const pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
  const cur = Math.min(Math.max(1, +params.get('page') || 1), pages);
  const items = list.slice((cur - 1) * PER_PAGE, cur * PER_PAGE);

  const groups = [];
  for (const [uid, h] of items) {
    const label = dayLabel(h.t);
    if (!groups.length || groups[groups.length - 1].label !== label) groups.push({ label, items: [] });
    groups[groups.length - 1].items.push([byUid.get(uid), h]);
  }
  const time = (ms) => new Date(ms).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
  const sub = (s, h) => `${icon('folder', 'sm')} ${esc(capName(s.category))} · `
    + (h.done ? `${icon('check', 'sm')} Đã nghe xong` : `<span class="hpos">${hposText(s, h)}</span>`)
    + ` · ${time(h.t)}`;

  $('histView').innerHTML = `
    <div class="crumbs"><a href="#/">${icon('bookOpen', 'sm')} Kho truyện</a> <span class="sep">${icon('right', 'sm')}</span> <b>Lịch sử nghe</b></div>
    <div class="toolbar">
      <h1>${icon('history')} Lịch sử nghe</h1><span class="count">${list.length} truyện</span>
      <span class="spacer"></span>
      <div class="tabs">${Object.entries(HIST_TABS).map(([k, l]) => `<a class="tab${k === tab ? ' active' : ''}" href="#/history?tab=${k}">${l}</a>`).join('')}</div>
      ${total ? `<button class="icon-btn" id="clearHist">${icon('trash')} Xoá tất cả</button>` : ''}
    </div>
    ${groups.length ? groups.map((g) => `<h3 class="day-h">${g.label}</h3>
      <div class="alist">${g.items.map(([s, h]) => `<div class="hcard">${rowHtml(s, sub(s, h))}<button class="rm" data-rm="${esc(s.uid)}" title="Xoá khỏi lịch sử">${icon('x', 'sm')}</button></div>`).join('')}</div>`).join('')
      : '<div class="empty">Chưa có lịch sử nghe.</div>'}
    <div class="pager" id="histPager">${pagerHtml(cur, pages)}</div>`;
  libMarkPlaying();
  if (!keep) window.scrollTo(0, 0);

  const go = (n) => { location.hash = `#/history?tab=${tab}&page=${n}`; };
  $('histPager').onclick = (e) => { const b = e.target.closest('button[data-page]'); if (b && !b.disabled) go(+b.dataset.page); };
  $('histPager').onsubmit = (e) => { e.preventDefault(); const v = parseInt(e.target.querySelector('input').value); if (v) go(v); };
  const clr = $('clearHist');
  if (clr) clr.onclick = () => {
    if (!confirm('Xoá toàn bộ lịch sử nghe? (xoá trên mọi thiết bị đang đồng bộ)')) return;
    histDel(histList().map(([uid]) => uid));
    renderHistory(params);
  };
}

// =====================================================================
// Trang yêu thích — #/favorites?s=<nguồn>&page=  (hàng nút nguồn như Yêu thích của Video / Ảnh, anh Thai 2026-12-23;
// bỏ ♡ ngay trên trang: hàng vẫn còn để bấm lại hoàn tác, lần mở sau mới mất)
// =====================================================================
async function renderFavorites(params, keep = false) {
  if (!(await ensureStories())) return;
  document.title = 'Yêu thích – Kho Truyện';
  const all = favList().filter((uid) => byUid.has(uid)), cnt = new Map(); // nguồn ⇒ số truyện yêu thích
  for (const uid of all) { const k = sourceOf(byUid.get(uid)); cnt.set(k, (cnt.get(k) || 0) + 1); }
  const src = params.get('s') || '';
  if (src && !cnt.has(src)) cnt.set(src, 0);
  const list = src ? all.filter((uid) => sourceOf(byUid.get(uid)) === src) : all;
  const link = (s, n) => { const p = new URLSearchParams(); if (s) p.set('s', s); if (n > 1) p.set('page', n); return '#/favorites' + (p.size ? '?' + p : ''); };
  const tab = (k, label, n) => `<a class="tab${k === src ? ' active' : ''}" href="${esc(link(k))}">${esc(label)} <span class="gn">${n}</span></a>`;
  const srcTabs = cnt.size > 1 || src ? `<div class="tabs fav-src">${tab('', 'Tất cả', all.length)}${[...cnt].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k, n]) => tab(k, capName(k), n)).join('')}</div>` : '';
  const pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
  const cur = Math.min(Math.max(1, +params.get('page') || 1), pages);
  $('histView').innerHTML = `
    <div class="crumbs"><a href="#/">${icon('bookOpen', 'sm')} Kho truyện</a> <span class="sep">${icon('right', 'sm')}</span> <b>Yêu thích</b></div>
    ${srcTabs}
    <div class="toolbar"><h1>${icon('heart')} Yêu thích${src ? ' · ' + esc(capName(src)) : ''}</h1><span class="count">${list.length} truyện</span></div>
    ${list.length ? `<div class="alist">${list.slice((cur - 1) * PER_PAGE, cur * PER_PAGE).map((uid) => rowHtml(byUid.get(uid))).join('')}</div>`
      : `<div class="empty">Chưa có truyện yêu thích nào${src ? ' ở ' + esc(capName(src)) : ''}.<br><small>Bấm nút ♡ trên hàng truyện để thêm vào đây.</small></div>`}
    <div class="pager" id="histPager">${pagerHtml(cur, pages)}</div>`;
  libMarkPlaying();
  if (!keep) window.scrollTo(0, 0);
  const go = (n) => { location.hash = link(src, n); };
  $('histPager').onclick = (e) => { const b = e.target.closest('button[data-page]'); if (b && !b.disabled) go(+b.dataset.page); };
  $('histPager').onsubmit = (e) => { e.preventDefault(); const v = parseInt(e.target.querySelector('input').value); if (v) go(v); };
}

// =====================================================================
// Xem nhanh tóm tắt ngay ở danh sách (bảng bật từ đáy), không phải vào trang chi tiết
// =====================================================================
const qsumCache = new Map(); // uid ⇒ html tóm tắt đã tải
let qsumUid = null;
function quickSumSheet() {
  let el = $('qsumSheet');
  if (el) return el;
  document.body.insertAdjacentHTML('beforeend', `
    <div class="sheet" id="qsumSheet" hidden>
      <div class="sheet-box" role="dialog" aria-modal="true" aria-labelledby="qsumHead">
        <div class="sheet-head"><span class="qsum-title" id="qsumHead"></span><button class="ab-btn" data-close title="Đóng">${icon('x')}</button></div>
        <div class="sheet-list sum-body sum-sheet-body" id="qsumBody"></div>
        <div class="qsum-foot" id="qsumFoot"></div>
      </div>
    </div>`);
  el = $('qsumSheet');
  el.addEventListener('click', (e) => {
    if (e.target === el || e.target.closest('[data-close]')) return closeQuickSum();
    const b = e.target.closest('[data-qact]');
    if (!b) return;
    const uid = qsumUid;
    closeQuickSum();
    if (b.dataset.qact === 'play') playStory(uid);
    else location.hash = readLink(uid, b.dataset.qact);
  });
  return el;
}
async function openQuickSum(uid) {
  const el = quickSumSheet();
  const story = (await STORIES).find((x) => x.uid === uid);
  if (!story) return;
  qsumUid = uid;
  $('qsumHead').textContent = story.title;
  $('qsumFoot').innerHTML = story.has_raw
    ? `<button class="qsum-btn" data-qact="play">${icon('headphones', 'sm')} Nghe</button>
       <button class="qsum-btn primary" data-qact="raw">${icon('bookOpen', 'sm')} Đọc truyện</button>`
    : `<button class="qsum-btn primary" data-qact="sum">${icon('bookOpen', 'sm')} Mở trang truyện</button>`;
  const body = $('qsumBody');
  body.scrollTop = 0;
  el.hidden = false;
  document.documentElement.classList.add('sheet-open');
  el.querySelector('[data-close]').focus();
  if (qsumCache.has(uid)) { body.innerHTML = qsumCache.get(uid); return; }
  body.innerHTML = '<div class="empty"><div class="spinner"></div>Đang tải tóm tắt...</div>';
  try {
    const res = await fetch(`${story.sum_base}/${story.id}`);
    if (!res.ok) throw new Error();
    const html = summaryHtml(await res.text());
    qsumCache.set(uid, html);
    if (qsumUid === uid) body.innerHTML = html;
  } catch (e) {
    if (qsumUid === uid) body.innerHTML = '<div class="empty">Không đọc được bản tóm tắt.</div>';
  }
}
function closeQuickSum() {
  const el = $('qsumSheet');
  if (!el || el.hidden) return;
  el.hidden = true;
  qsumUid = null;
  document.documentElement.classList.remove('sheet-open');
}
window.addEventListener('hashchange', closeQuickSum);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeQuickSum(); });

// =====================================================================
// Sự kiện (dùng chung danh sách + lịch sử + yêu thích)
// =====================================================================
function onRowClick(e) {
  const fav = e.target.closest('[data-fav]');
  if (fav) { onFavClick(fav); return true; }
  // Bấm ô bìa ⇒ phát luôn (không mở trang), như Local Cinema
  const cover = e.target.closest('.arow[data-uid] .acover');
  if (cover) { playStory(cover.closest('.arow').dataset.uid); return true; }
  const rm = e.target.closest('[data-rm]');
  if (rm) { histDel([rm.dataset.rm]); renderHistory(new URLSearchParams(location.hash.split('?')[1] || '')); return true; }
  const sum = e.target.closest('[data-sum]');
  if (sum) { openQuickSum(sum.dataset.sum); return true; }
  const dup = e.target.closest('[data-dup]');
  if (dup) { const s = byUid.get(dup.dataset.dup); if (s) showDupModal(s, trungMap[s.uid]); return true; }
  const row = e.target.closest('.arow[data-uid]');
  if (row) { location.hash = readLink(row.dataset.uid, row.dataset.mode); return true; }
  return false;
}
$('histView').addEventListener('click', onRowClick);
$('libView').addEventListener('click', (e) => {
  if (onRowClick(e)) return;
  const src = e.target.closest('.src-ck[data-src]');
  if (src) {
    const k = src.dataset.src;
    lib.srcs = k === 'all' ? [] : lib.srcs.includes(k) ? lib.srcs.filter((x) => x !== k) : [...lib.srcs, k];
    applyFilter();
    return;
  }
  const cat = e.target.closest('.tag[data-cat]');
  if (cat) {
    const c = cat.dataset.cat;
    lib.cats = c === 'all' ? [] : lib.cats.includes(c) ? lib.cats.filter((x) => x !== c) : [...lib.cats, c];
    $('catSearch').value = '';
    applyFilter();
    $('catList').scrollLeft = 0;
    return;
  }
  const tag = e.target.closest('.tag[data-tag]');
  if (tag) {
    // "Tất cả" ⇒ bỏ hết tag; tag đã chọn ⇒ bỏ; tag khác ⇒ thêm (truyện phải có đủ các tag đã chọn)
    const t = tag.dataset.tag;
    lib.tags = t === 'all' ? [] : lib.tags.includes(t) ? lib.tags.filter((x) => x !== t) : [...lib.tags, t];
    $('tagSearch').value = '';
    applyFilter();
    $('tagList').scrollLeft = 0; // điện thoại: dải tag vuốt ngang ⇒ về đầu để thấy tag vừa chọn (đã xếp lên đầu)
    return;
  }
  const chip = e.target.closest('#sortChips .chip');
  if (chip) {
    if (lib.sort === chip.dataset.sort) lib.rev = !lib.rev;   // bấm lại chip đang chọn ⇒ đảo chiều
    else { lib.sort = chip.dataset.sort; lib.rev = false; }   // chip khác ⇒ chọn mới, chiều mặc định
    applyFilter(); return;
  }
  const pg = e.target.closest('#pager button[data-page]');
  if (pg && !pg.disabled) goPage(+pg.dataset.page);
});
$('pager').addEventListener('submit', (e) => {
  e.preventDefault();
  const v = parseInt(e.target.querySelector('input').value);
  if (v) goPage(v);
});
$('hideDone').onchange = () => { lib.hideDone = $('hideDone').checked; applyFilter(); };
$('dupFilter').onchange = () => { lib.dup = $('dupFilter').value; applyFilter(); };
$('tagMore').onclick = () => { showAllTags = !showAllTags; applyFilter(false); };
$('catMore').onclick = () => { showAllCats = !showAllCats; applyFilter(false); };
let cqTimer;
$('catSearch').addEventListener('input', () => { clearTimeout(cqTimer); cqTimer = setTimeout(() => applyFilter(false), 150); });
let tqTimer;
$('tagSearch').addEventListener('input', () => { clearTimeout(tqTimer); tqTimer = setTimeout(() => applyFilter(false), 150); });
// =====================================================================
// Ô tìm kiểu Local Cinema (anh Thai chốt 2026-11-27): gõ tới đâu thả xuống 8 truyện khớp tới đó + "Xem tất cả N kết quả";
// KHÔNG lọc cả danh sách theo từng phím. Enter / "Xem tất cả" ⇒ danh sách = kết quả. Xoá trắng ô ⇒ về danh sách đầy đủ.
// Khớp: mọi từ (bỏ dấu) đều có trong tên / tên file / tag ⇒ số "Xem tất cả N" = số truyện ở danh sách kết quả.
// =====================================================================
const qWords = (q) => removeAccents(q.trim()).split(/\s+/).filter(Boolean);
// fd = kết quả server tìm cả bản dịch (media.js mFind); chưa có / server tắt ⇒ tìm theo tên gốc
const qMatch = (s, words, fd) => (fd && words.length ? fd.story.has(s.uid) : words.every((w) => s._q.includes(w)));
const qFind = (q) => (typeof mFindGet === 'function' && q ? mFindGet(q) : null);
const qDrop = document.createElement('div');
qDrop.className = 'qdrop'; qDrop.hidden = true;
$('searchBox').append(qDrop);
let qTimer;
// Đang ở mode Video / Hình ảnh ⇒ ô tìm header tìm trong mode đó (media.js)
const qMedia = () => typeof mIsRoute === 'function' && mIsRoute(location.hash);
function qSuggest() {
  if (qMedia()) return mHeadSuggest(qDrop, $('searchInput').value);
  const words = qWords($('searchInput').value);
  if (!words.length || !libReady) { qDrop.hidden = true; return; }
  // Xếp gợi ý: tên chứa nguyên cụm đã gõ ⇒ tên có đủ các từ (đầu từ) ⇒ còn lại (khớp tag / tên file)
  const phrase = words.join(' '), best = [[], [], []];
  let n = 0;
  const fd = qFind($('searchInput').value);
  if (!fd && typeof mFindSoon === 'function') mFindSoon($('searchInput').value);
  for (const s of sortedByName) {
    // Gợi ý theo đúng bộ lọc đang chọn (Nguồn đã tích, Tag, Ẩn truyện đã nghe) ⇒ "Xem tất cả N" = số ở danh sách kết quả
    if (!srcOk(s) || (lib.hideDone && histGet(s.uid)?.done) || !dupOk(s) || !lib.tags.every((t) => s._tags.has(t)) || !qMatch(s, words, fd)) continue;
    n++;
    const t = s._t ??= ' ' + removeAccents(s.title).replace(/[^a-z0-9]+/g, ' ');
    const r = t.includes(' ' + phrase) ? 0 : words.every((w) => t.includes(' ' + w)) ? 1 : 2;
    if (best[r].length < 8) best[r].push(s);
  }
  const hits = best.flat().slice(0, 8);
  qDrop.innerHTML = hits.length ? hits.map((s) => {
    const ch = storyChapters(s);
    return `<a class="qitem" href="${readLink(s.uid, s.has_raw ? 'raw' : 'sum')}">
      <span class="acover" style="--h:${coverHue(s)}">${icon('headphones')}</span>
      <span class="qtext"><span class="qtitle">${esc(s.title)}</span><span class="qsub">${esc(capName(sourceOf(s)))} · ${esc(rowTags(s))} · ${Math.max(1, ch)} chương · ${fmtListen(s.size)}</span></span>
    </a>`;
  }).join('') + `<button type="button" class="qall">Xem tất cả ${n} kết quả</button>`
    : '<div class="qnone">Không có kết quả</div>';
  qDrop.hidden = false;
}
function qCommit() {
  clearTimeout(qTimer);
  qDrop.hidden = true; $('searchInput').blur();
  if (qMedia()) return mHeadCommit($('searchInput').value);
  lib.q = $('searchInput').value.trim();
  if (location.hash !== '#/' && location.hash !== '') location.hash = '#/';
  applyFilter();
  setTimeout(() => { $('viewTitle').scrollIntoView({ block: 'start' }); window.scrollBy(0, -70); }, 50);
}
$('searchInput').addEventListener('input', () => {
  clearTimeout(qTimer);
  if (!$('searchInput').value.trim() && qMedia()) { // xoá trắng ở danh sách đang lọc ⇒ bỏ tìm
    qDrop.hidden = true;
    if (/[?&]q=/.test(location.hash)) mHeadCommit('');
    return;
  }
  if (!$('searchInput').value.trim() && lib.q) { qDrop.hidden = true; lib.q = ''; applyFilter(); return; } // xoá trắng ⇒ bỏ tìm
  qTimer = setTimeout(qSuggest, 150);
});
$('searchInput').addEventListener('focus', () => { if ($('searchInput').value.trim()) qSuggest(); });
// Ô tìm nằm trong <form> ⇒ nút Nhập / Tìm của bàn phím ảo (kể cả lúc đang gõ dấu tiếng Việt, Android không báo phím Enter)
// luôn gửi form ⇒ chốt tìm + blur ô ⇒ bàn phím ẩn đi
$('searchBox').addEventListener('submit', (e) => { e.preventDefault(); qCommit(); });
$('searchBox').addEventListener('click', (e) => { if (!e.target.closest('.qdrop')) $('searchInput').focus(); }); // bấm kính lúp = bấm ô
$('searchInput').addEventListener('keydown', (e) => { if (e.key === 'Escape') qDrop.hidden = true; });
$('searchInput').addEventListener('blur', () => { qDrop.hidden = true; });
qDrop.addEventListener('mousedown', (e) => e.preventDefault()); // bấm thẻ không làm ô tìm mất focus trước khi click
qDrop.addEventListener('click', (e) => {
  if (e.target.closest('.qall')) { e.preventDefault(); qCommit(); return; }
  if (e.target.closest('.qitem')) { qDrop.hidden = true; $('searchInput').blur(); }
});
addEventListener('hashchange', () => { qDrop.hidden = true; });
let sTimer;
window.addEventListener('scroll', () => {
  if ($('libView').hidden) return;
  clearTimeout(sTimer);
  sTimer = setTimeout(() => { if ($('libView').hidden) return; libScroll = window.scrollY; saveLibState(); }, 150); // đã sang trang khác ⇒ không ghi đè chỗ cuộn
}, { passive: true });


// =====================================================================
// Tên truyện tối đa 2 dòng (tính cả nhãn "Mới" / "N chương"); dài quá ⇒ giữ đầu + cuối tên, cắt GIỮA bằng "…"
// (anh Thai chốt 2026-11-26: cuối tên hay có số tập / "(cuối)"). CSS không cắt giữa được ⇒ đo bằng JS, dò nhị phân
// số ký tự giữ lại. Chạy lại khi danh sách vẽ lại (MutationObserver) và khi đổi cỡ màn hình.
// =====================================================================
function fitTitle(el) {
  const tt = el.querySelector('.tt');
  if (!tt) return;
  const w = el.clientWidth;
  if (!w || el.dataset.fw === String(w)) return; // đang ẩn / đã cắt đúng độ rộng này ⇒ thôi
  const full = tt.dataset.full;
  if (tt.textContent !== full) tt.textContent = full;
  el.dataset.fw = w;
  const h0 = el.getBoundingClientRect().height;
  const max = (parseFloat(getComputedStyle(el).lineHeight) || 19) * 2 + 2;
  if (h0 <= max) { tt.removeAttribute('title'); return; }
  const set = (n) => {
    const a = Math.ceil(n * 0.55), b = n - a;
    tt.textContent = full.slice(0, a).trimEnd() + '…' + (b ? full.slice(full.length - b).trimStart() : '');
  };
  let lo = 6, hi = full.length - 1, best = 6;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    set(mid);
    if (el.getBoundingClientRect().height <= max) { best = mid; lo = mid + 1; } else hi = mid - 1;
  }
  set(best);
  tt.title = full; // giữ tay / rê chuột ⇒ thấy tên đầy đủ
}
function fitTitles(root = document) {
  root.querySelectorAll('.arow .title').forEach(fitTitle);
}
let fitRaf = 0;
const fitSoon = () => { cancelAnimationFrame(fitRaf); fitRaf = requestAnimationFrame(() => fitTitles()); };
// Chỉ theo dõi 3 khung danh sách được vẽ lại bằng innerHTML (không theo dõi cả trang: chính việc cắt tên cũng là thay đổi
// ⇒ lặp vô hạn; thanh phát đổi chữ mỗi câu ⇒ đo lại cả danh sách vô ích)
const fitObs = new MutationObserver(fitSoon);
for (const id of ['storyList', 'resumeList', 'histView']) if ($(id)) fitObs.observe($(id), { childList: true });
window.addEventListener('resize', fitSoon);
