// Dịch ảnh truyện tranh sang tiếng Việt NGAY TRÊN TRÌNH DUYỆT (2026-12-07) — không cần máy tính / exe như Local Cinema
// (Local Cinema dịch bằng Google Dịch hình ảnh trong exe Electron; điện thoại Android làm server không chạy được exe).
// Cách làm: Tesseract.js (nhận chữ trên ảnh — lần đầu tải bộ chữ vài MB / ngôn ngữ, trình duyệt lưu lại) ⇒ Google dịch
// (translate_a, chung mTtGoogle của media.js) ⇒ vẽ lại ảnh: phủ màu nền lên chỗ chữ gốc + viết chữ Việt ⇒ thay ảnh trong
// trình đọc bằng ảnh đã dịch (blob). Chạm ảnh đã dịch ⇒ xem ảnh gốc ⇄ bản dịch.
// Kém hơn Google Dịch hình ảnh: OCR hay đọc sai chữ viết tay / chữ dọc trong bong bóng, có trang không nhận ra chữ nào.
// ⇒ (2026-12-08) Ưu tiên Google Lens trên server (lens_mode.py, /media/lens): tự nhận ngôn ngữ, chất lượng như Google Dịch
// hình ảnh. Tesseract chỉ còn là đường dự phòng khi server chưa cài chrome-lens-py / Lens lỗi.
// ireader.js gọi: imtMenuHtml, imtBind, imtWant (đổi trang), imtCached (dựng ảnh), imtTap (chạm ảnh), imtStop (rời trình đọc).
const IMT_LIB = 'https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js';
const IMT_LANGS = { jpn: 'Nhật', jpn_vert: 'Nhật (chữ dọc)', chi_sim: 'Trung giản thể', chi_tra: 'Trung phồn thể', kor: 'Hàn', eng: 'Anh' };
const IMT_DEF = { ehentai: 'jpn' };          // ngôn ngữ mặc định theo nguồn (đổi trong menu ⋯, nhớ theo nguồn)
// Dịch trước (anh Thai 2026-12-08: không chờ cuộn tới mới dịch): Lens trên server ⇒ 40 trang kế (thường trọn chương),
// 3 trang song song; Tesseract chạy trên máy đang xem (nặng CPU) ⇒ 4 trang kế, từng trang một.
// Giữ tối đa 120 ảnh đã dịch; đầy ⇒ bỏ ảnh XA trang đang đọc nhất (không bỏ ảnh vừa dịch trước).
const IMT_AHEAD = 40, IMT_AHEAD_OCR = 4, IMT_PAR = 3, IMT_KEEP = 120;
const IMT_MAX_PX = 12e6;                     // ảnh lớn hơn (dải webtoon dài) ⇒ thu nhỏ trước khi đọc chữ / vẽ (giới hạn canvas iPhone)
const imt = { lib: null, worker: null, wlang: '', wP: null, cache: new Map(), q: [], busy: 0, pct: '' };

const imtLang = (src) => lsGet('imt-lang:' + src) || IMT_DEF[src] || 'jpn';
const imtKey = (i) => `${ir.lang}|${ir.files[i]}`;

// ---- Menu ⋯ của trình đọc: nút Dịch + chọn ngôn ngữ gốc ----
function imtMenuHtml(src) {
  const cur = imtLang(src);
  return `<button class="rd-btn" id="rdMt" title="Dịch chữ trên ảnh sang tiếng Việt">${icon('languages')}<span class="rd-ml"></span></button>
    <label class="rd-mtlang" id="rdSayRateRow">Tốc độ đọc: <select id="rdSayRate">${IMT_SAY_RATES.map((r) => `<option value="${r}">${r}x</option>`).join('')}</select></label>
    <label class="rd-mtlang" id="rdMtLangRow">Chữ gốc: <select id="rdMtLang">${Object.entries(IMT_LANGS).map(([k, v]) => `<option value="${k}" ${k === cur ? 'selected' : ''}>${v}</option>`).join('')}</select></label>`;
}
function imtPaint() {
  const b = irQ('rdMt');
  if (!b) return;
  b.classList.toggle('on', !!ir.mt);
  b.querySelector('.rd-ml').textContent = ir.mt ? 'Tắt dịch (xem ảnh gốc)' : 'Dịch sang tiếng Việt';
}
function imtBind() {
  ir.mt = lsGet('imt-on') === '1';
  ir.lang = imtLang(ir.b.src);
  imtPaint();
  irQ('rdMt').onclick = () => {
    ir.mt = !ir.mt;
    lsSet('imt-on', ir.mt ? '1' : '0');
    imtPaint();
    if (ir.mt) imtWant(ir.cur);
    else { imtStop(); imtStatus(''); imtShowAll(false); }
  };
  const sel = irQ('rdMtLang');
  for (const ev of ['click', 'pointerdown']) sel.parentElement.addEventListener(ev, (e) => e.stopPropagation()); // không đóng menu
  sel.onchange = () => {
    lsSet('imt-lang:' + ir.b.src, sel.value);
    ir.lang = sel.value;
    imt.q = [];
    imtShowAll(false);
    if (ir.mt) imtWant(ir.cur);
  };
  imt.lensFor = null;              // mở trình đọc ⇒ hỏi lại server có Lens không (ẩn ô chọn ngôn ngữ nếu có)
  imtLensOk();
  if (ir.mt) imtWant(ir.cur);
}

// ---- Hàng đợi: trang đang đọc trước, rồi các trang kế (dịch trước); Lens ⇒ IMT_PAR trang song song ----
// Dịch TỪ VỊ TRÍ ĐANG ĐỌC trở về sau (2026-12-09): cuộn nhanh qua nhiều trang ⇒ chờ dừng cuộn 350ms mới xếp hàng
// (không thì trang lướt qua cũng bị dịch); trang đang dịch dở mà đã ở phía trên (đã cuộn qua) / quá xa ⇒ huỷ, nhường chỗ.
function imtWant(i) {
  if (!ir || !ir.mt) return;
  imtShow(i);
  imtSayPage(i);
  clearTimeout(imt.wantT);
  imt.wantT = setTimeout(() => imtWantNow(i), imt.busy ? 350 : 0);
}
async function imtWantNow(i) {
  if (!ir || !ir.mt || i !== ir.cur) return;
  const r0 = ir, lens = await imtLensOk();
  if (ir !== r0 || !ir.mt) return;
  const ahead = lens ? IMT_AHEAD : IMT_AHEAD_OCR, want = [];
  for (const [k, v] of imt.run || []) if (v.i < i || v.i > i + ahead || v.b !== ir.b.id) { v.ac.abort(); imt.run.delete(k); }
  for (let k = i; k <= i + ahead && k < ir.files.length; k++) if (!irIsVid(ir.files[k]) && !imt.cache.has(imtKey(k)) && !imt.run?.has(imtKey(k))) want.push(k);
  imt.q = want; // trang ngoài tầm (đã cuộn qua / nhảy trang) bỏ khỏi hàng đợi
  imtShow(i);
  for (let n = imt.busy; n < (lens ? IMT_PAR : 1) && imt.q.length; n++) imtPump();
  imtProgress();
}
async function imtPump() {
  imt.busy++;
  imt.run ??= new Map();       // key ⇒ { i, b, ac } (ac: huỷ khi trang đã bị cuộn qua)
  try {
    while (ir && ir.mt && imt.q.length) {
      const i = imt.q.shift(), key = imtKey(i), r0 = ir, ac = new AbortController();
      if (imt.cache.has(key) || imt.run.has(key)) { imtShow(i); continue; }
      imt.run.set(key, { i, b: r0.b.id, ac });
      imtProgress();
      let res;
      try { res = await imtPage(irSrc(i), ir.lang, ac.signal); } catch (e) { if (!ac.signal.aborted) console.warn('[dịch ảnh]', e); res = { err: e.message || String(e) }; }
      if (imt.run.get(key)?.ac === ac) imt.run.delete(key);
      if (ac.signal.aborted) continue;     // đã huỷ ⇒ không lưu lỗi, cuộn lại tới trang này sẽ dịch lại
      res.i = i; res.b = r0.b.id;
      imtPut(key, res);
      if (ir !== r0) continue;
      if (res.err && i === ir.cur) imtStatus(`Lỗi dịch trang ${i + 1}: ${res.err}`, 4000);
      else if (!res.err && !res.url && i === ir.cur) imtStatus(`Trang ${i + 1}: không thấy chữ để dịch`, 2500);
      imtShow(i);
      imtSayPage(i);
      imtProgress();
    }
  } finally {
    imt.busy--;
    if (ir && !imt.busy) imtProgress();
  }
}
// Dòng trạng thái: trang đang đọc chưa dịch xong ⇒ "Đang dịch trang X…"; còn lại chỉ báo số trang đang dịch trước
function imtProgress() {
  if (!ir || !ir.mt) return;
  const st = irQ('rdMtSt');
  if (st && /^Lỗi|không thấy chữ/.test(st.textContent) && !st.hidden) return;
  const left = imt.q.length + (imt.run?.size || 0);
  if (imt.run?.has(imtKey(ir.cur)) || imt.q.includes(ir.cur)) imtStatus(`Đang dịch trang ${ir.cur + 1}…`);
  else imtStatus(left ? `Dịch trước ${left} trang…` : '', 0);
}
function imtPut(key, res) {
  imt.cache.set(key, res);
  // đầy ⇒ bỏ ảnh xa trang đang đọc nhất (bộ khác ⇒ xa nhất)
  while (imt.cache.size > IMT_KEEP) {
    let far = null, d = -1;
    for (const [k, v] of imt.cache) {
      const dd = !ir || v.b !== ir.b.id ? 1e9 : Math.abs(v.i - ir.cur);
      if (dd > d) { d = dd; far = k; }
    }
    const v = imt.cache.get(far);
    if (v.url) URL.revokeObjectURL(v.url);
    imt.cache.delete(far);
  }
}
function imtStatus(msg, ms = 0) {
  const el = irQ('rdMtSt');
  if (!el) return;
  clearTimeout(imt.stT);
  el.textContent = msg;
  el.hidden = !msg;
  if (msg && ms) imt.stT = setTimeout(() => { el.hidden = true; }, ms);
}

// ---- Thay ảnh trên màn hình ----
const imtImgs = (i) => [...document.querySelectorAll(`#rdBody .rd-page[data-i="${i}"] > img`), ...(ir.mode === 'page' && ir.cur === i ? document.querySelectorAll('#rdStage > img') : [])];
// irMedia gọi khi dựng ảnh trang i: đã có bản dịch ⇒ dùng luôn
function imtCached(i) {
  if (!ir || !ir.mt || !ir.lang) return '';
  return imt.cache.get(imtKey(i))?.url || '';
}
function imtShow(i) {
  const url = imtCached(i);
  if (!url) return;
  for (const im of imtImgs(i)) if (!im.dataset.orig) { im.dataset.orig = im.src; im.src = url; im.classList.add('rd-mtd'); }
}
function imtShowAll(on) {
  document.querySelectorAll('#rdBody img.rd-mtd').forEach((im) => {
    if (!on && im.dataset.orig) { im.src = im.dataset.orig; delete im.dataset.orig; delete im.dataset.tr; im.classList.remove('rd-mtd'); }
  });
}
// Chạm ảnh đã dịch ⇒ đổi ảnh gốc ⇄ bản dịch. Trả true nếu đã xử lý (trình đọc khỏi ẩn / hiện thanh trên)
function imtTap(t) {
  if (!ir || !ir.mt || !(t instanceof HTMLImageElement) || !t.classList.contains('rd-mtd')) return false;
  if (t.dataset.tr) { t.src = t.dataset.tr; delete t.dataset.tr; } else { t.dataset.tr = t.src; t.src = t.dataset.orig; }
  imtStatus(t.dataset.tr ? 'Ảnh gốc — chạm lại để xem bản dịch' : 'Bản dịch', 1500);
  return true;
}
function imtStop() {
  imtSayStop();
  imt.q = [];
  clearTimeout(imt.wantT);
  for (const v of imt.run?.values() || []) v.ac.abort();
  imt.run?.clear();
}

// =====================================================================
// Dịch 1 ảnh: tải ⇒ đọc chữ ⇒ dịch ⇒ vẽ. Trả { url: blob ảnh đã dịch } | { url: '' } (không có chữ) | lỗi ném ra
// =====================================================================
function imtLoadLib() {
  return imt.lib || (imt.lib = new Promise((ok, no) => {
    const s = document.createElement('script');
    s.src = IMT_LIB;
    s.onload = () => ok(window.Tesseract);
    s.onerror = () => { imt.lib = null; no(new Error('không tải được bộ nhận chữ (mất mạng?)')); };
    document.head.appendChild(s);
  }));
}
async function imtWorker(lang) {
  if (imt.wlang === lang && imt.wP) return imt.wP;
  const old = imt.wP;
  imt.wlang = lang;
  imt.wP = (async () => {
    if (old) (await old.catch(() => null))?.terminate();
    const T = await imtLoadLib();
    return T.createWorker(lang, 1, {
      logger: (m) => {
        if (/loading|initializ/i.test(m.status) && m.progress < 1) imtStatus(`Lần đầu: tải bộ nhận chữ ${IMT_LANGS[lang]}… ${Math.round(m.progress * 100)}%`);
      },
    });
  })();
  imt.wP.catch(() => { if (imt.wlang === lang) { imt.wP = null; imt.wlang = ''; } });
  return imt.wP;
}

// ---- Google Lens qua server (lens_mode.py, 2026-12-08): tự nhận ngôn ngữ, đọc chữ như Google Dịch hình ảnh, server vẽ
// sẵn chữ Việt ⇒ trả ảnh đã dịch. Server chưa cài / Lens lỗi liên tiếp ⇒ quay về Tesseract bên dưới.
function imtLensOk() {
  if (imt.lensFor !== MAPI) {
    imt.lensFor = MAPI;
    imt.lensFail = 0;
    imt.lens = fetch(mU('/media/lens/ok')).then((r) => r.json()).then((j) => !!j.ok, () => false);
    imt.lens.then((ok) => { const row = irQ('rdMtLangRow'); if (row) row.hidden = ok; });   // Lens tự nhận ngôn ngữ
  }
  return imt.lens;
}
// Ảnh nằm trên chính server ⇒ gửi đường dẫn (bỏ mã khoá), server tự tải ảnh — khỏi tải ảnh lên từ máy đang xem
function imtServerPath(src) {
  if (!src.startsWith(MAPI + '/')) return '';
  const u = new URL(src);
  u.searchParams.delete('k');
  return u.pathname + u.search;
}
async function imtLens(src, signal) {
  const p = imtServerPath(src);
  if (!p || !(await imtLensOk())) return null;
  try {
    // &t=1: bản server trả kèm các câu (X-Lens-Text) ⇒ khỏi dùng ảnh cũ trình duyệt đã lưu (không có câu)
    const r = await fetch(mU('/media/lens?t=1&p=' + encodeURIComponent(p)), { signal });
    if (r.status === 204) return { url: '' };
    if (!r.ok) {
      const msg = (await r.text()).slice(0, 150) || 'HTTP ' + r.status;
      if (/tải ảnh lỗi/.test(msg)) return { err: msg.replace(/^Lens lỗi: /, '') }; // ảnh hỏng, không phải Lens hỏng ⇒ không tắt Lens
      throw new Error(msg);
    }
    imt.lensFail = 0;
    return { url: URL.createObjectURL(await r.blob()), texts: imtLensTexts(r.headers.get('X-Lens-Text')) };
  } catch (e) {
    if (signal?.aborted) throw e;   // huỷ vì đã cuộn qua ⇒ không tính là Lens hỏng
    console.warn('[dịch ảnh] Lens lỗi ⇒ dùng Tesseract cho trang này:', e);
    if (++imt.lensFail >= 3) imt.lens = Promise.resolve(false);   // hỏng hẳn (Google đổi API?) ⇒ thôi gọi tới lúc đổi server
    return null;
  }
}

// Header X-Lens-Text: base64 của JSON utf-8 [{x0, y0, x1, y1 (tỉ lệ 0–1), t}]
function imtLensTexts(h) {
  if (!h) return [];
  try { return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(h), (c) => c.charCodeAt(0)))); } catch (e) { return []; }
}

async function imtPage(src, lang, signal) {
  const viaLens = await imtLens(src, signal);
  if (viaLens) return viaLens;
  const r = await fetch(src, { signal });
  if (!r.ok) throw new Error('tải ảnh HTTP ' + r.status);
  const blob = await r.blob();
  if (/gif/i.test(blob.type)) return { url: '' };
  const bmp = await createImageBitmap(blob);
  const k = Math.min(1, Math.sqrt(IMT_MAX_PX / (bmp.width * bmp.height)));
  const W = Math.round(bmp.width * k), H = Math.round(bmp.height * k);
  const c = document.createElement('canvas');
  c.width = W; c.height = H;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(bmp, 0, 0, W, H);
  bmp.close?.();

  const w = await imtWorker(lang);
  signal?.throwIfAborted();
  const { data } = await w.recognize(c);
  const paras = imtGroups(data.lines || []);
  if (!paras.length) return { url: '' };

  // Truyện tranh tiếng Anh hay viết IN HOA ⇒ đổi về chữ thường trước khi dịch (không thì bản dịch cũng in hoa hết)
  const tr = await mTtGoogle(paras.map((p) => (/\p{Ll}/u.test(p.text) ? p.text : p.text.toLowerCase().replace(/(^|[.!?]\s+)(\p{L})/gu, (m, a, c) => a + c.toUpperCase()))));
  // Màu nền mỗi ô = màu viền quanh chữ (đo TRƯỚC khi phủ ô nào) ⇒ bong bóng trắng phủ trắng, nền tối phủ tối
  const bg = paras.map((p) => imtEdgeColor(g, p, W, H));
  // Cỡ chữ tối thiểu tính theo khổ hiện trên màn (ảnh 1500px hiện ở 400px ⇒ chữ ảnh phải to gấp ~3,7 mới đọc được)
  const scale = W / Math.min(900, innerWidth || 900);
  const texts = [];
  paras.forEach((p, n) => {
    const t = (tr[n] || '').trim();
    if (!t || t.toLowerCase() === p.text.toLowerCase()) return;
    imtDraw(g, p, t, bg[n], scale, W, H);
    texts.push({ x0: p.x / W, y0: p.y / H, x1: (p.x + p.w) / W, y1: (p.y + p.h) / H, t });
  });
  if (!texts.length) return { url: '' };
  const out = await new Promise((ok) => c.toBlob(ok, 'image/jpeg', 0.9));
  return { url: URL.createObjectURL(out), texts };
}

// Tesseract hay gộp cả trang thành 1 đoạn ⇒ tự gom: lấy từng DÒNG (lọc dòng đọc kém = nét vẽ bị tưởng là chữ), dòng nằm sát
// nhau (cách < ~1 cỡ chữ) ⇒ cùng 1 bong bóng. Chữ dọc (dòng cao hơn rộng) ⇒ đọc từ phải sang trái.
const IMT_CJK_RE = /[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}ー、。！？…「」]/u;
// Khoảng trắng OCR chèn giữa chữ Trung / Nhật ⇒ bỏ; giữa chữ Latin ⇒ giữ
const imtClean = (t) => t.replace(/\s+/g, ' ').replace(/(?<=[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}ー、。！？…「」]) | (?=[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}ー、。！？…「」])/gu, '').trim();
function imtGroups(lines) {
  const L = lines.map((l) => {
    const { x0, y0, x1, y1 } = l.bbox;
    return { t: imtClean(l.text), conf: l.confidence, x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  }).filter((l) => l.conf >= 50 && l.w >= 6 && l.h >= 6 && /\p{L}/u.test(l.t));
  const par = L.map((_, i) => i);
  const root = (i) => (par[i] === i ? i : (par[i] = root(par[i])));
  for (let i = 0; i < L.length; i++) {
    for (let j = i + 1; j < L.length; j++) {
      const a = L[i], b = L[j], s = 1.3 * Math.min(a.w, a.h, b.w, b.h);
      if (a.x - s < b.x + b.w && b.x - s < a.x + a.w && a.y - s < b.y + b.h && b.y - s < a.y + a.h) par[root(i)] = root(j);
    }
  }
  const G = new Map();
  L.forEach((l, i) => { const r = root(i); if (!G.has(r)) G.set(r, []); G.get(r).push(l); });
  const out = [];
  for (const ls of G.values()) {
    const vert = ls.every((l) => l.h > 1.5 * l.w);
    ls.sort((a, b) => (vert ? b.x - a.x : a.y - b.y));
    let text = '';
    for (const l of ls) text += text && !IMT_CJK_RE.test(text.slice(-1)) && !IMT_CJK_RE.test(l.t[0]) ? ' ' + l.t : l.t;
    if ((text.match(/\p{L}/gu) || []).length < 2) continue;
    const x = Math.min(...ls.map((l) => l.x)), y = Math.min(...ls.map((l) => l.y));
    out.push({ text, x, y, w: Math.max(...ls.map((l) => l.x + l.w)) - x, h: Math.max(...ls.map((l) => l.y + l.h)) - y });
  }
  return out;
}

function imtEdgeColor(g, p, W, H) {
  const pad = 3, x = Math.max(0, p.x - pad), y = Math.max(0, p.y - pad);
  const w = Math.min(W - x, p.w + 2 * pad), h = Math.min(H - y, p.h + 2 * pad);
  const d = g.getImageData(x, y, w, h).data;
  let r = 0, gg = 0, b = 0, n = 0;
  const add = (i) => { r += d[i]; gg += d[i + 1]; b += d[i + 2]; n++; };
  for (let i = 0; i < w; i++) { add(i * 4); add(((h - 1) * w + i) * 4); }
  for (let j = 0; j < h; j++) { add(j * w * 4); add((j * w + w - 1) * 4); }
  r /= n; gg /= n; b /= n;
  const lum = 0.299 * r + 0.587 * gg + 0.114 * b;
  return { fill: `rgb(${r | 0},${gg | 0},${b | 0})`, ink: lum > 140 ? '#111' : '#fff' };
}

// Viết chữ Việt vào ô: thử cỡ chữ từ to tới nhỏ; không vừa ⇒ nới ô rộng / cao dần (chữ dọc Nhật: ô hẹp cao)
function imtDraw(g, p, text, col, scale, W, H) {
  const minFs = Math.max(9, 11 * scale), maxFs = Math.max(minFs, Math.min(30 * scale, p.h * 0.9));
  const font = (fs) => `600 ${fs}px "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`;
  let fit = null, box = null;
  for (const grow of [1, 1.35, 1.8, 2.4, 3.2]) {
    const w = Math.min(W, p.w * grow + 4 * scale), h = Math.min(H, p.h * Math.sqrt(grow) + 4 * scale);
    for (let fs = maxFs; fs >= minFs; fs -= Math.max(1, fs * 0.08)) {
      g.font = font(fs);
      const lines = imtWrap(g, text, w * 0.94);
      if (lines && lines.length * fs * 1.18 <= h) { fit = { fs, lines }; break; }
    }
    box = { w, h };
    if (fit) break;
  }
  if (!fit) { g.font = font(minFs); fit = { fs: minFs, lines: imtWrap(g, text, box.w * 0.94, true) }; box.h = Math.min(H, Math.max(box.h, fit.lines.length * minFs * 1.18 + 4)); }
  const cx = p.x + p.w / 2, cy = p.y + p.h / 2;
  const x = Math.max(0, Math.min(W - box.w, cx - box.w / 2)), y = Math.max(0, Math.min(H - box.h, cy - box.h / 2));
  g.fillStyle = col.fill;
  g.fillRect(p.x - 2, p.y - 2, p.w + 4, p.h + 4);           // xoá chữ gốc
  g.fillRect(x, y, box.w, box.h);
  g.fillStyle = col.ink;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  const lh = fit.fs * 1.18, top = y + box.h / 2 - (fit.lines.length - 1) * lh / 2;
  fit.lines.forEach((l, k) => g.fillText(l, x + box.w / 2, top + k * lh));
}
// Ngắt dòng theo từ; 1 từ dài hơn ô ⇒ null (thử cỡ nhỏ hơn), trừ khi force (cắt cả từ)
function imtWrap(g, text, maxW, force = false) {
  const out = [];
  let line = '';
  for (const word of text.split(/\s+/)) {
    const t = line ? line + ' ' + word : word;
    if (g.measureText(t).width <= maxW) { line = t; continue; }
    if (line) out.push(line);
    if (g.measureText(word).width <= maxW) { line = word; continue; }
    if (!force) return null;
    let part = '';
    for (const ch of word) { if (g.measureText(part + ch).width > maxW && part) { out.push(part); part = ch; } else part += ch; }
    line = part;
  }
  if (line) out.push(line);
  return out;
}

// =====================================================================
// Nút Đọc (anh Thai 2026-12-22): trang dịch xong ⇒ đọc lời thoại bằng giọng Google (ttsUrl), thứ tự như truyện tranh Nhật:
// PHẢI ⇒ TRÁI, trên ⇒ dưới. Tốc độ RIÊNG (anh chốt, mặc định 2x): ô "Tốc độ đọc" trong menu ⋯ của trình đọc, đồng bộ mọi máy
// qua hist "set:imgsayrate" (như set:subrate của phụ đề). Đọc hết trang thì DỪNG (anh chốt: không tự lật); sang trang khác khi nút đang bật ⇒
// đọc trang đó. Câu + vị trí: Lens (header X-Lens-Text) / Tesseract (imtPage) ⇒ res.texts.
// =====================================================================
const imtSay = { el: null, tok: 0, page: '' };
const IMT_SAY_RATES = [1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3], IMT_SAY_DEF = 2;
const imtSayRate = () => { const r = +histGet('set:imgsayrate')?.v; return IMT_SAY_RATES.includes(r) ? r : IMT_SAY_DEF; };   // page: khoá trang đã / đang đọc ⇒ không đọc lại khi imtShow gọi lần nữa
// Xếp hàng: bong bóng chồng nhau theo chiều dọc ≥ 1/2 bề cao cái thấp hơn ⇒ cùng hàng (đọc phải ⇒ trái); hàng trên đọc trước
function imtOrder(texts) {
  const rows = [];
  for (const t of [...texts].sort((a, b) => a.y0 - b.y0)) {
    const r = rows.find((r) => Math.min(r.y1, t.y1) - Math.max(r.y0, t.y0) >= 0.5 * Math.min(r.y1 - r.y0, t.y1 - t.y0));
    if (r) { r.items.push(t); r.y0 = Math.min(r.y0, t.y0); r.y1 = Math.max(r.y1, t.y1); } else rows.push({ y0: t.y0, y1: t.y1, items: [t] });
  }
  rows.sort((a, b) => a.y0 - b.y0);
  return rows.flatMap((r) => r.items.sort((a, b) => b.x1 - a.x1)).map((t) => t.t);
}
// Logo / watermark / chữ ghi công ⇒ không đọc (anh Thai 2026-12-22). Đo trên truyện thật: độ tương phản KHÔNG tách được
// (lời dẫn nền tối chênh 16–55, logo 87–122) ⇒ dựa vào (1) địa chỉ web / mã kiểu "ACG414" / dòng ghi công nhóm dịch,
// (2) CÙNG CHỖ + CÙNG CHỮ GỐC trên ≥ 3 trang của bộ (tên truyện chạy ở mép trang). Chỉ cùng chỗ thì không đủ: truyện hay
// đặt khung lời dẫn cùng góc mọi trang (thử thật: bỏ nhầm lời dẫn). 2 trang chưa tính: có bộ trùng nguyên 1 cặp trang
const IMT_MARK_RE = /\b[\w-]+\.(?:com|net|org|cc|me|io|xyz|top|info|moe|tv|vip|club|cn)\b|www\.|https?:|@\w{3,}|\b[A-Za-z]{2,}\d{3,}\b|翻[譯译]|校[對对]|嵌字|[汉漢]化|修[圖图]|scan(?:lat|ned)|translat(?:ed|or|ion)\s*(?:by|:)|raws?\b/i;
const imtNk = (t) => (t.s || t.t).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
// chữ gốc giống nhau (OCR đọc lệch vài chữ vẫn tính): trùng / chứa nhau / chung ≥ 60% cặp 2 chữ liền nhau. Trước so tập
// ký tự ⇒ lời dẫn Trung / Nhật khác nhau mà cùng góc (第二天 / 第三天) dễ bị coi là trùng ⇒ bỏ nhầm (anh Thai báo thiếu lời dẫn)
const imtBigrams = (s) => { const o = new Set(); for (let i = 0; i < s.length - 1; i++) o.add(s.slice(i, i + 2)); return o; };
function imtSame(a, b) {
  if (!a || !b) return false;
  if (a === b || (Math.min(a.length, b.length) >= 4 && (a.includes(b) || b.includes(a)))) return true;
  const A = imtBigrams(a), B = imtBigrams(b);
  if (!A.size || !B.size) return false;
  let n = 0;
  for (const c of A) if (B.has(c)) n++;
  return (2 * n) / (A.size + B.size) >= 0.6;
}
function imtIsMark(t, i) {
  if (IMT_MARK_RE.test(t.s || '') || IMT_MARK_RE.test(t.t)) return true;
  const cx = (t.x0 + t.x1) / 2, cy = (t.y0 + t.y1) / 2, k = imtNk(t);
  let n = 1;
  for (const v of imt.cache.values()) {
    if (v.b !== ir.b.id || v.i === i || !v.texts) continue;
    if (v.texts.some((u) => Math.abs((u.x0 + u.x1) / 2 - cx) < 0.03 && Math.abs((u.y0 + u.y1) / 2 - cy) < 0.03 && imtSame(k, imtNk(u))) && ++n >= 3) return true;
  }
  return false;
}
// Mỗi bong bóng ⇒ 1 lần đọc (anh Thai 2026-12-22: trước cắt từng câu ⇒ nghỉ giữa câu lâu). Google đọc ≤ 200 ký tự / lần ⇒
// bong bóng dài mới chia, gộp các câu tới ~180 ký tự. Trả [{ t, gap }]: gap = mẩu đầu của bong bóng mới (chỉ chỗ này mới nghỉ)
function imtChunks(lines) {
  const out = [];
  for (const line of lines) {
    let cur = '', first = true;
    // bỏ mẩu không có chữ cái (số / dấu lẻ "15."); bong bóng 1 chữ ("Ơ~", "À!") vẫn đọc — trước đòi ≥ 2 chữ ⇒ đọc thiếu
    const push = (x) => { x = x.trim(); if (/\p{L}/u.test(x)) { out.push({ t: x, gap: first && out.length > 0 }); first = false; } };
    for (let s of line.replace(/\s+/g, ' ').trim().match(/[^.!?…]+[.!?…]*["”']?\s*/g) || []) {
      s = s.trim();
      while (s.length > 180) { const k = s.lastIndexOf(' ', 180); if (cur) { push(cur); cur = ''; } push(s.slice(0, k > 40 ? k : 180)); s = s.slice(k > 40 ? k + 1 : 180); }
      if (cur && cur.length + 1 + s.length > 180) { push(cur); cur = ''; }
      cur = cur ? cur + ' ' + s : s;
    }
    if (cur) push(cur);
  }
  return out;
}
// Tải sẵn giọng + cắt im lặng đầu / cuối file Google (ttsAnalyze của reader.js, như mode Truyện) ⇒ câu nối liền.
// Nhớ 40 mẩu gần nhất; trạm lỗi / không giải mã được ⇒ phát thẳng link Google như cũ
const IMT_GAP = 250;   // ms nghỉ khi sang bong bóng mới (trước đây cả tải + im lặng file ~0,5–1,5s)
const imtVoice = new Map();
function imtVoiceGet(t) {
  let p = imtVoice.get(t);
  if (p) { imtVoice.delete(t); imtVoice.set(t, p); return p; }
  p = fetch(TTS_FETCH + encodeURIComponent(ttsSay(t)))
    .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); })
    .then(async (buf) => URL.createObjectURL((await imtTrim(buf.slice(0))) || new Blob([buf], { type: 'audio/mpeg' })))
    .catch(() => null);
  imtVoice.set(t, p);
  while (imtVoice.size > 40) { const [k, v] = imtVoice.entries().next().value; imtVoice.delete(k); v.then((u) => u && URL.revokeObjectURL(u)); }
  return p;
}
// Cắt im lặng đầu / cuối như ttsAnalyze (reader.js) nhưng chừa 0,15s đầu: loa Android cần ~0,1–0,3s khởi động, file chỉ chừa
// 0,03s ⇒ nuốt mất âm đầu (anh Thai báo đọc thiếu chữ). Ở 2x, 0,15s chỉ còn ~0,08s nghe được
async function imtTrim(buf) {
  try {
    const C = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!C) return null;
    const ab = await new C(1, 2, 24000).decodeAudioData(buf);
    const d = ab.getChannelData(0), sr = ab.sampleRate, TH = 0.004;
    let i = 0; while (i < d.length && Math.abs(d[i]) < TH) i++;
    let j = d.length - 1; while (j > i && Math.abs(d[j]) < TH) j--;
    if (i >= j) return null;
    const lead = Math.round(0.15 * sr), a = Math.max(0, i - lead), b = Math.min(d.length, j + Math.round(0.08 * sr));
    const pad = lead - (i - a);   // file gốc ít im lặng đầu hơn 0,15s ⇒ chèn thêm im lặng cho đủ
    const f = new Float32Array(pad + (b - a));
    f.set(d.subarray(a, b), pad);
    return pcmToWav(f, sr);
  } catch (e) { return null; }
}
// Các mẩu cần đọc của trang i (đã bỏ logo, đúng thứ tự); null nếu chưa dịch xong
function imtSayParts(i) {
  const res = imt.cache.get(imtKey(i));
  return res ? imtChunks(imtOrder((res.texts || []).filter((t) => !imtIsMark(t, i)))) : null;
}
function imtSayPaint() {
  const b = irQ('rdSay');
  if (!b) return;
  b.classList.toggle('on', !!ir.say);
  b.innerHTML = icon(ir.say ? 'volume' : 'volumeX');
  b.title = ir.say ? 'Tắt đọc lời thoại' : 'Đọc lời thoại (dịch xong đọc giọng Google)';
}
function imtSayBind() {
  ir.say = lsGet('imt-say') === '1';
  imtSayPaint();
  const rs = irQ('rdSayRate');
  rs.value = imtSayRate();
  for (const ev of ['click', 'pointerdown']) rs.parentElement.addEventListener(ev, (e) => e.stopPropagation()); // không đóng menu
  rs.onchange = () => {
    histSet('set:imgsayrate', { v: +rs.value });
    if (imtSay.el) imtSay.el.defaultPlaybackRate = imtSay.el.playbackRate = imtSayRate();   // câu đang đọc đổi luôn
  };
  irQ('rdSay').onclick = (e) => {
    e.stopPropagation();
    ir.say = !ir.say;
    lsSet('imt-say', ir.say ? '1' : '0');
    imtSayPaint();
    if (!ir.say) { imtSayStop(); imtStatus('Đã tắt đọc', 1200); return; }
    // tạo loa ngay trong lúc chạm (iPhone / Chrome chỉ cho phát tiếng sau thao tác của người dùng)
    if (!imtSay.el) imtSay.el = new Audio();
    imtSay.el.play().catch(() => {});
    if (!ir.mt) irQ('rdMt').click();   // chưa bật dịch ⇒ bật luôn, dịch xong tự đọc
    imtSay.page = '';
    imtSayPage(ir.cur);
  };
  imtSay.page = '';
  if (ir.say) imtSayPage(ir.cur);   // mở trình đọc khi nút đang bật ⇒ trang đã dịch sẵn thì đọc luôn
}
function imtSayStop() {
  imtSay.tok++;
  imtSay.page = '';
  if (imtSay.el) { imtSay.el.onended = imtSay.el.onerror = null; imtSay.el.pause(); }
}
// imtWant (đổi trang) + imtPump (trang vừa dịch xong) gọi
function imtSayPage(i) {
  if (!ir || !ir.say || !ir.mt || i !== ir.cur) return;
  const key = ir.b.id + '|' + imtKey(i);
  if (imtSay.page === key) return;
  const res = imt.cache.get(imtKey(i));
  if (imtSay.page) imtSayStop();   // đang đọc trang khác ⇒ dừng
  if (!res) return;                // chưa dịch xong ⇒ imtPump gọi lại khi xong
  imtSay.page = key;
  const parts = imtSayParts(i);
  for (const x of parts) imtVoiceGet(x.t);                       // tải sẵn cả trang (3–4 luồng song song của trình duyệt)
  for (const x of imtSayParts(i + 1) || []) imtVoiceGet(x.t);    // + trang kế nếu đã dịch ⇒ lật sang là đọc ngay
  if (!parts.length) {
    imtStatus(res.url && !res.texts ? `Trang ${i + 1}: bản dịch cũ chưa có lời để đọc` : `Trang ${i + 1}: không có lời thoại để đọc`, 2000);
    return;
  }
  const my = ++imtSay.tok, a = imtSay.el || (imtSay.el = new Audio());
  let n = 0;
  const next = async (v = 0) => {
    if (my !== imtSay.tok || !ir) return;
    if (n >= parts.length) { imtStatus(`Đọc xong trang ${i + 1}`, 1500); return; }
    const t0 = performance.now(), blob = v ? null : await imtVoiceGet(parts[n].t);
    if (my !== imtSay.tok || !ir) return;
    // chỉ nghỉ khi sang bong bóng mới; thời gian chờ tải đã tính vào khoảng nghỉ
    if (parts[n].gap) { const w = IMT_GAP - (performance.now() - t0); if (w > 0) await new Promise((r) => setTimeout(r, w)); if (my !== imtSay.tok || !ir) return; }
    a.onended = () => { n++; next(); };
    a.onerror = () => { if (v < 1) next(v + 1); else { n++; next(); } };   // lỗi ⇒ thử link Google trực tiếp 1 lần rồi bỏ mẩu
    a.src = blob || ttsUrl(parts[n].t, v);
    a.defaultPlaybackRate = a.playbackRate = imtSayRate();
    a.play().catch((e) => { if (e && e.name === 'NotAllowedError') imtStatus('Chạm nút Đọc lần nữa để cho phép phát tiếng', 3000); });
    imtStatus(`Đọc trang ${i + 1}: ${n + 1}/${parts.length}`, 0);
  };
  next();
}
