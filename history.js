// Lịch sử đọc dùng chung nhiều thiết bị — lưu trên máy (localStorage) + đồng bộ qua server (bản gốc ở 1 GitHub Gist bí mật).
// hist = { [uid]: { ch: chương, i: câu, n: số câu của chương, cp: {chương: % đã nghe}, t: thời điểm sửa (ms), done: nghe xong, del: đã xoá } }
// Yêu thích cũng nằm trong hist (khoá "fav:<uid>" = { on, t }) ⇒ đồng bộ chung, gộp theo t như lịch sử.
// Xoá = đánh dấu del (không xoá hẳn) ⇒ đồng bộ sang máy kia không bị máy kia đẩy ngược lại.
// Đồng bộ: gộp từng truyện lấy bản mới hơn (t lớn hơn) ⇒ 2 máy không đè nhau. Không cần token (xem cuối file).

const HIST_FILE = 'kho-truyen-history.json';
let hist = loadHist();

function loadHist() {
  try { const h = JSON.parse(lsGet('hist')); if (h) return h; } catch (e) {}
  // Lần đầu: chuyển dữ liệu cũ (progress_<uid> = {index, time}, tts_pos_<uid> = {ch, i}) sang bảng mới
  const h = {};
  try {
    for (let k = 0; k < localStorage.length; k++) {
      const key = localStorage.key(k);
      if (!key || !key.startsWith('progress_')) continue;
      const uid = key.slice(9);
      const p = JSON.parse(localStorage.getItem(key));
      if (!p) continue;
      h[uid] = { ch: p.index || 0, i: 0, t: p.time || 0 };
      const pos = JSON.parse(localStorage.getItem('tts_pos_' + uid));
      if (pos && pos.ch === h[uid].ch) h[uid].i = pos.i || 0;
    }
  } catch (e) {}
  lsSet('hist', JSON.stringify(h));
  return h;
}

const histGet = (uid) => (hist[uid] && !hist[uid].del ? hist[uid] : null);
// Các mục còn hiệu lực: [[uid, h], ...] mới nhất trước
// (khoá "say:" = Đổi từ khi đọc của reader.js; "set:" = cài đặt đồng bộ (media.js set:subrate); "m:<id>" = video / bộ ảnh của mode Video + Hình ảnh, "later:" = Xem sau — media.js tự đọc, không lẫn vào lịch sử truyện)
const histList = () => Object.entries(hist).filter(([k, h]) => !h.del && !k.startsWith('fav:') && !k.startsWith('m:') && !k.startsWith('later:') && !k.startsWith('mf:') && !k.startsWith('mdir:') && !k.startsWith('mh:') && !k.startsWith('w:') && !k.startsWith('say:') && !k.startsWith('set:')).sort((a, b) => (b[1].t || 0) - (a[1].t || 0));

// ---- Yêu thích ----
const favOn = (uid) => !!(hist['fav:' + uid] && hist['fav:' + uid].on);
function favToggle(uid) {
  hist['fav:' + uid] = { on: !favOn(uid), t: Date.now() };
  lsSet('hist', JSON.stringify(hist));
  syncSoon();
  return favOn(uid);
}
// Truyện yêu thích, mới thêm trước
const favList = () => Object.entries(hist).filter(([k, h]) => k.startsWith('fav:') && h.on).sort((a, b) => b[1].t - a[1].t).map(([k]) => k.slice(4));
function histSet(uid, patch) {
  const old = hist[uid] && !hist[uid].del ? hist[uid] : { ch: 0, i: 0 };
  hist[uid] = { ...old, ...patch, t: Date.now() };
  lsSet('hist', JSON.stringify(hist));
  syncSoon();
}
function histDel(uids) {
  const t = Date.now();
  for (const uid of uids) hist[uid] = { del: true, t };
  lsSet('hist', JSON.stringify(hist));
  syncSoon();
}
// Tiến độ 0..1 của truyện: (số chương trước chương đang nghe + phần đã nghe của chương đó) / tổng chương
function histPct(h, chapters) {
  if (!h) return 0;
  if (h.done) return 1;
  if (!chapters) return 0;
  return Math.min(1, ((h.ch || 0) + (h.n ? (h.i || 0) / h.n : 0)) / chapters);
}
// ---- File truyện đổi tên vì có chương mới (gia-dinh-nam-0125.txt → -0144.txt) ⇒ uid đổi ----
// stories.json ghi uid cũ ở s.was ⇒ chuyển lịch sử + yêu thích sang uid mới; uid cũ đánh dấu xoá (máy khác đồng bộ về cũng
// không hiện lại). Truyện đã nghe xong ⇒ thành đang nghe dở ở chương mới đầu tiên.
let histMoves = []; // [[uid cũ, uid mới, số chương của file cũ]]
function histMoveFrom(stories) {
  histMoves = [];
  for (const s of stories) for (const w of s.was || []) histMoves.push([w, s.uid, chapterCount(w)]);
  if (histApplyMoves()) {
    lsSet('hist', JSON.stringify(hist));
    syncSoon();
    window.dispatchEvent(new Event('histchange'));
  }
}
function histApplyMoves() {
  let changed = false;
  const t = Date.now();
  for (const [from, to, oldN] of histMoves) {
    const h = hist[from];
    if (h && !h.del) {
      // uid mới đã có lịch sử (vd nghe trên máy khác sau khi đổi tên) ⇒ giữ bản đó, chỉ bỏ uid cũ
      if (!histGet(to)) hist[to] = h.done && oldN ? { ...h, done: false, ch: oldN, i: 0, n: 0 } : h;
      hist[from] = { del: true, t };
      changed = true;
    }
    const f = hist['fav:' + from];
    if (f && f.on) {
      if (!favOn(to)) hist['fav:' + to] = f;
      hist['fav:' + from] = { on: false, t };
      changed = true;
    }
  }
  return changed;
}
onStoriesLoaded(histMoveFrom); // không tự tải stories.json (chỉ mode Truyện mới tải) — tải xong mới dời lịch sử

function histMerge(remote) {
  let changed = false;
  for (const [uid, r] of Object.entries(remote || {})) {
    const l = hist[uid];
    if (!l || (r.t || 0) > (l.t || 0)) { hist[uid] = r; changed = true; }
  }
  // Máy khác chưa chuyển uid cũ ⇒ bản tải về có thể mang lại mục uid cũ
  if (changed && histApplyMoves()) syncSoon();
  if (changed) {
    lsSet('hist', JSON.stringify(hist));
    window.dispatchEvent(new Event('histchange'));
  }
  return changed;
}

// =====================================================================
// Đồng bộ (2026-12-09): KHÔNG cần token. Gist chung (mã ghi sẵn — GitHub cho đọc Gist bí mật không cần token) giữ link
// server (tunnel.py ghi) + bản lịch sử. Ghi lịch sử: gửi cả lịch sử máy này lên server (POST /media/hist) ⇒ server gộp,
// trả bản chung, tự ghi lên Gist bằng token của nó. Server tắt ⇒ chỉ đọc Gist, thay đổi giữ trên máy, bật lại là đẩy tiếp.
// =====================================================================
const GIST_ID = '6b5a7dab10d46263338dd3c790004f72', GIST_OWNER = 'huuthaia2';
const sync = { state: 'off', msg: '', dirty: false, busy: null, timer: null, gistAt: 0 };
try { localStorage.removeItem('gistToken'); localStorage.removeItem('gistId'); } catch (e) {}

// Đọc Gist không token: GitHub cho 60 lần / giờ / IP ⇒ tối đa 1 lần / phút
async function pullGist() {
  if (Date.now() - sync.gistAt < 60e3) return false;
  sync.gistAt = Date.now();
  let sv, hv;
  try {
    // Đọc qua gist.githubusercontent.com (CDN, KHÔNG tính hạn mức API 60 lần/giờ/IP — PC hết lượt ⇒ web mất link server ⇒
    // không Media, không lịch sử chung, anh Thai 2026-12-09). ?t= ⇒ bỏ qua cache 5 phút của CDN, lấy bản mới nhất.
    const raw = (name) => fetch(`https://gist.githubusercontent.com/${GIST_OWNER}/${GIST_ID}/raw/${name}?t=${Date.now()}`, { cache: 'no-store' })
      .then((r) => (r.ok ? r.text() : r.status === 404 ? '' : Promise.reject(new Error(`GitHub báo lỗi ${r.status}`))));
    [sv, hv] = await Promise.all([raw('kho-truyen-server.json'), raw(HIST_FILE)]);
  } catch (e) { // dự phòng: API (có hạn mức)
    const res = await fetch('https://api.github.com/gists/' + GIST_ID, { cache: 'no-store', headers: { Accept: 'application/vnd.github+json' } });
    if (!res.ok) throw new Error(`GitHub báo lỗi ${res.status}`);
    const g = await res.json(), f = g.files[HIST_FILE];
    sv = g.files['kho-truyen-server.json']?.content || '';
    hv = f ? (f.truncated ? await (await fetch(f.raw_url, { cache: 'no-store' })).text() : f.content) : '';
  }
  if (sv && typeof mServerSet === 'function') { try { mServerSet(JSON.parse(sv)); } catch (e) {} }
  if (hv) histMerge(JSON.parse(hv || '{}'));
  return true;
}

const histServer = () => (typeof mHistServer === 'function' ? mHistServer() : null);

async function serverHist(keepalive = false) {
  const r = histServer();
  if (!r) throw new Error('Server đang tắt');
  // text/plain ⇒ request "đơn giản", trình duyệt không hỏi preflight CORS
  const res = await fetch(r.url.replace(/\/+$/, '') + '/media/hist?k=' + encodeURIComponent(r.key || ''), {
    method: 'POST', keepalive, cache: 'no-store', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify(hist),
  });
  if (!res.ok) throw new Error(`Server báo lỗi ${res.status}`);
  return res.json();
}

function setSyncState(st, msg = '') {
  sync.state = st;
  sync.msg = msg;
}

// Đồng bộ ngay: gửi lên server + gộp bản chung. Lỗi ⇒ đọc Gist (có thể link server vừa đổi) rồi thử lại 1 lần.
async function syncNow() {
  if (sync.busy) return sync.busy;
  sync.busy = (async () => {
    setSyncState('busy');
    const send = async () => { sync.dirty = false; histMerge(await serverHist()); };
    try {
      if (!histServer()) await pullGist();
      await send();
      setSyncState('ok');
    } catch (e) {
      sync.dirty = true;
      try {
        const before = JSON.stringify(histServer());
        if (await pullGist() && JSON.stringify(histServer()) !== before) { await send(); setSyncState('ok'); return; }
        setSyncState(histServer() ? 'err' : 'off', e.message);
      } catch (e2) { setSyncState('err', e2.message); }
    } finally { sync.busy = null; }
  })();
  return sync.busy;
}
// Hẹn đồng bộ. KHÔNG huỷ hẹn cũ khi có thay đổi mới (trước đây mỗi câu đọc xong lại huỷ ⇒ nghe liên tục thì không bao giờ
// đẩy lên). Đang nghe ⇒ 60s / lần, không nghe ⇒ 8s. soon = true (vd vừa bấm dừng) ⇒ đẩy sau 3s.
function syncSoon(soon = false) {
  sync.dirty = true;
  const delay = soon ? 3000 : (typeof playing !== 'undefined' && playing ? 60000 : 8000);
  if (sync.timer && !soon) return;
  clearTimeout(sync.timer);
  sync.timer = setTimeout(() => { sync.timer = null; syncNow(); }, delay);
}

// Rời tab / tắt màn hình ⇒ gửi ngay (keepalive: trình duyệt vẫn gửi nốt dù trang bị đóng băng; giới hạn 64 KB)
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') {
    if (sync.dirty && histServer()) { sync.dirty = false; clearTimeout(sync.timer); sync.timer = null; serverHist(true).catch(() => { sync.dirty = true; }); }
  } else syncNow();
});

setSyncState('off');
syncNow();
