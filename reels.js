// Lướt video kiểu TikTok cho bộ twitter của mode Hình ảnh: #/img/reels/<id> (Kho Truyện, 2026-12-07)
// Port từ Local Cinema public/reels.js. Video = link mp4 video.twimg.com qua proxy /m (media.js mP).
// Mỗi video 1 màn (scroll-snap dọc), vuốt / lăn chuột (1 nấc = 1 video) / giữ chuột kéo / phím ↑↓ / nút ▲▼; chỉ video đang
// hiện được phát. Chỉ khung ±2 quanh video đang xem có nội dung, src chỉ gắn cho video đang xem ±1 ⇒ bộ nhiều video vẫn nhẹ.
// Lấp màn: tỉ lệ video gần tỉ lệ màn ⇒ phủ kín; lệch nhiều ⇒ giữ trọn khung trên nền mờ vẽ từ khung hình.
// Video ngang trên điện thoại dọc ⇒ nút "Xem ngang" (xoay cả màn 90°).
// Thanh dưới: thanh tua, phát / dừng, thời gian, "Tự lướt", tốc độ, loa — nhớ theo máy.
// Bỏ so với Local Cinema: dải ảnh nhỏ khung đầu video (cần ffmpeg trên server) ⇒ "k / N" chỉ mở ô nhảy tới video.

let rl = null;
const RL_RATES = [0.5, 0.75, 1, 1.25, 1.5, 2];
const RL_MOUNT = 2, RL_KEEP = 4;

// Tách file của bộ thành ảnh / video (i = chỉ số trong cả bộ)
const rlSplit = (files) => {
  const all = files.map((u, i) => ({ u, i }));
  return { vids: all.filter((f) => irIsVid(f.u)), imgs: all.filter((f) => !irIsVid(f.u)) };
};

async function rlOpen(data, id, root) {
  const b = data.byId.get(id);
  if (!b) { root.innerHTML = '<div class="empty">Không tìm thấy bộ.</div>'; return; }
  const want = location.hash;
  rlLeave();
  document.documentElement.classList.add('reading');
  root.innerHTML = '<div class="empty"><div class="spinner"></div>Đang mở...</div>';
  const d = await irDetail(id);
  if (location.hash !== want) return;
  const { vids, imgs } = rlSplit(d?.files || []);
  if (!vids.length) { location.replace('#/img/view/' + id); return; }
  const imgN = imgs.length;
  document.title = b.title + ' – Kho Truyện';
  // Hết video ⇒ lướt tiếp bộ kế (cùng thư mục, có video)
  const sibs = mByName(data.all).filter((x) => x.f === b.f && x.vids), nx = sibs[sibs.indexOf(b) + 1];
  const start = Math.min(vids.length - 1, Math.max(0, +irLs.get('mv-reel-' + id, 0) || 0));
  rl = {
    b, id, vids, cur: -1, onKey: null, onResize: null, land: false, mounted: new Set(),
    muted: irLs.get('mv-reel-muted', '0') === '1',
    auto: irLs.get('mv-reel-auto', '0') === '1',
    rate: RL_RATES.includes(+irLs.get('mv-reel-rate', 1)) ? +irLs.get('mv-reel-rate', 1) : 1,
  };

  root.innerHTML = `<div class="reels" id="rlRoot">
    <div class="reels-bar">
      <button class="rd-btn" id="rlBack" title="Quay lại">${icon('left')}</button>
      <div class="rd-title"><b>${esc(b.title)}</b><span class="sub">${esc(mLast(b.f))}</span></div>
      <button class="rd-pageno" id="rlNo" title="Chọn video"></button>
      ${imgN ? `<a class="rd-pageno" id="rlImgs" href="#/img/view/${id}" title="Xem ảnh">${icon('image', 'sm')} ${imgN}</a>` : ''}
      ${mFavBtn(b.id, 'rd-btn')}
      <button class="rd-btn rl-landx" id="rlLandX" title="Thoát xem ngang">${icon('minimize')}</button>
    </div>
    <div class="rd-strip rl-jump" id="rlStrip" hidden>
      <div class="rd-strip-h">
        <form id="rlJump"><span>Video</span><input type="number" min="1" max="${vids.length}" inputmode="numeric"><span>/ ${vids.length}</span><button class="icon-btn primary" type="submit">Đi</button></form>
        <button class="rd-btn" id="rlStripX" title="Đóng">${icon('x')}</button>
      </div>
    </div>
    <div class="reels-list" id="rlList">
      ${vids.map((f, k) => `<section class="reel" data-k="${k}"></section>`).join('')}
      <section class="reel reel-end">
        <div class="sub">Hết video (${vids.length})</div>
        ${nx ? `<a class="icon-btn primary" id="rlNext" href="#/img/reels/${nx.id}">Lướt tiếp: ${esc(nx.title)} ${icon('right')}</a>` : '<div class="sub">Đây là bộ cuối trong thư mục</div>'}
        ${imgN ? `<a class="icon-btn" href="#/img/view/${id}" data-rl-replace>${icon('image', 'sm')} Xem ảnh (${imgN})</a>` : ''}
      </section>
    </div>
    <div class="reels-nav">
      <button class="rd-btn" id="rlUp" title="Video trước (↑)">${icon('chevronUp')}</button>
      <button class="rd-btn" id="rlDown" title="Video sau (↓)">${icon('chevronUp')}</button>
    </div>
    <div class="reels-ctrl" id="rlCtrl">
      <div class="rd-seek" id="rlSeek"><i></i></div>
      <div class="reels-ctrl-row">
        <button class="rl-c" id="rlPlay" title="Phát / dừng (Space)"></button>
        <span class="rl-time" id="rlTime">0:00 / 0:00</span>
        <span class="spacer"></span>
        <button class="rl-c rl-sub" id="mSubBtn" type="button" hidden></button>
        <button class="rl-c rl-sub" id="mSubTts" type="button" hidden title="Đọc to phụ đề tiếng Việt bằng giọng Google">${icon('speech')}</button>
        <button class="rl-auto" id="rlAuto" title="Hết video tự sang video kế"><span>Tự lướt</span><i></i></button>
        <button class="rl-c rl-speed" id="rlSpeed" title="Tốc độ"></button>
        <button class="rl-c" id="rlMute" title="Bật / tắt tiếng (M)"></button>
      </div>
    </div>
  </div>`;
  const q = (s) => document.getElementById(s), list = q('rlList');
  q('rlBack').onclick = () => (inApp > 0 ? history.back() : (location.hash = mFolderLink('img', b.f)));
  // Ảnh ⇄ video / bộ kế: thay mục lịch sử (Back không vòng qua lại)
  root.querySelectorAll('#rlImgs, #rlNext, [data-rl-replace]').forEach((a) =>
    a.onclick = (e) => { e.preventDefault(); location.replace(a.getAttribute('href')); });
  q('rlLandX').onclick = () => rlLand(false);
  q('rlNo').onclick = () => { const s = q('rlStrip'); s.hidden = !s.hidden; if (!s.hidden) { const i = s.querySelector('input'); i.value = rl.cur >= 0 ? rl.cur + 1 : vids.length; i.select(); } };
  q('rlStripX').onclick = () => { q('rlStrip').hidden = true; };
  q('rlJump').onsubmit = (e) => {
    e.preventDefault();
    const n = Math.round(+e.target.querySelector('input').value);
    if (n) { list.children[Math.min(vids.length, Math.max(1, n)) - 1]?.scrollIntoView({ block: 'start' }); q('rlStrip').hidden = true; }
  };
  q('rlUp').onclick = () => rlGo(-1);
  q('rlDown').onclick = () => rlGo(1);
  q('rlPlay').onclick = () => rlToggle();
  q('rlMute').onclick = () => { rlSetMuted(!rl.muted); rlPlay(); };
  q('rlAuto').onclick = () => { rl.auto = !rl.auto; irLs.set('mv-reel-auto', rl.auto ? '1' : '0'); rlCtrlSync(); };
  q('rlSpeed').onclick = () => {
    rl.rate = RL_RATES[(RL_RATES.indexOf(rl.rate) + 1) % RL_RATES.length];
    irLs.set('mv-reel-rate', String(rl.rate));
    list.querySelectorAll('video').forEach((v) => { v.defaultPlaybackRate = v.playbackRate = rl.rate; });
    rlCtrlSync();
  };
  // Thanh tua: kéo chỉ vẽ thanh + thời gian, thả tay mới tua thật
  const bar = q('rlSeek');
  const seek = (e) => {
    const v = rlVid(), r = bar.getBoundingClientRect();
    if (!v?.duration) return;
    rl.seekF = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    bar.querySelector('i').style.width = rl.seekF * 100 + '%';
    q('rlTime').textContent = `${rlFmt(rl.seekF * v.duration)} / ${rlFmt(v.duration)}`;
  };
  bar.onpointerdown = (e) => { e.preventDefault(); bar.setPointerCapture(e.pointerId); bar.classList.add('drag'); seek(e); };
  bar.onpointermove = (e) => { if (bar.hasPointerCapture(e.pointerId)) seek(e); };
  bar.onpointerup = bar.onpointercancel = () => {
    bar.classList.remove('drag');
    const v = rlVid(), f = rl.seekF;
    rl.seekF = null;
    if (f != null && v?.duration) v.currentTime = f * v.duration;
    rlTimeSync();
  };

  // Chạm video ⇒ dừng / phát (vừa cuộn / vừa kéo chuột thì bỏ qua); nút Xem ngang
  list.addEventListener('click', (e) => {
    if (e.target.closest('.reel-land')) { e.stopPropagation(); rlLand(true); return; }
    if (!e.target.closest('.reel[data-k]') || e.target.closest('a, button')) return;
    if (Date.now() - (rl?.scrollAt || 0) > 250 && Date.now() - (rl?.dragAt || 0) > 300) rlToggle();
  });

  // Lăn chuột: mỗi lần lăn = đúng 1 video (gom sự kiện lăn liên tiếp, khoá 450ms sau mỗi lần chuyển)
  let wheelAcc = 0, wheelLock = 0;
  list.addEventListener('wheel', (e) => {
    if (e.ctrlKey) return;
    e.preventDefault();
    if (rl.land) return;
    if (Date.now() < wheelLock) { wheelAcc = 0; return; }
    wheelAcc += e.deltaY;
    if (Math.abs(wheelAcc) >= 30) { rlGo(wheelAcc > 0 ? 1 : -1); wheelAcc = 0; wheelLock = Date.now() + 450; }
  }, { passive: false });

  // Giữ chuột kéo lên / xuống như vuốt (cảm ứng thì trình duyệt tự cuộn + bắt dính)
  let drag = null;
  list.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'mouse' || e.button !== 0 || rl.land || e.target.closest('a, button')) return;
    e.preventDefault();
    drag = { y: e.clientY, top: list.scrollTop, k: rl.cur < 0 ? vids.length : rl.cur, moved: false };
  });
  list.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dy = e.clientY - drag.y;
    if (!drag.moved && Math.abs(dy) > 5) { drag.moved = true; list.style.scrollSnapType = 'none'; list.setPointerCapture(e.pointerId); }
    if (drag.moved) list.scrollTop = drag.top - dy;
  });
  const dragEnd = (e) => {
    if (!drag) return;
    const dy = e.clientY - drag.y, k = drag.k, moved = drag.moved;
    drag = null;
    if (!moved) return;
    rl.dragAt = Date.now();
    list.style.scrollSnapType = '';
    const step = Math.abs(dy) >= Math.min(60, list.clientHeight * 0.15) ? (dy < 0 ? 1 : -1) : 0;
    list.children[Math.min(list.children.length - 1, Math.max(0, k + step))]?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  list.addEventListener('pointerup', dragEnd);
  list.addEventListener('pointercancel', dragEnd);
  rl.onResize = () => list.querySelectorAll('.reel[data-k] video').forEach((v) => rlFit(v.parentElement, v));
  addEventListener('resize', rl.onResize);

  // Video đang xem = khung chiếm > nửa màn (mọi khung cao bằng khung nhìn ⇒ tính thẳng từ vị trí cuộn)
  list.addEventListener('scroll', () => {
    if (!rl || rl.land || !list.clientHeight) return;
    rl.scrollAt = Date.now();
    const k = Math.round(list.scrollTop / list.clientHeight);
    rlSetCur(k >= vids.length ? -1 : k);
  }, { passive: true });

  rl.onKey = (e) => {
    if (rl && e.key === 'Escape' && !q('rlStrip').hidden) { e.preventDefault(); q('rlStrip').hidden = true; return; }
    if (!rl || e.ctrlKey || e.altKey || e.metaKey || e.target.closest?.('input, textarea, select')) return;
    const act = { ArrowDown: () => rlGo(1), ArrowUp: () => rlGo(-1), ' ': () => rlToggle(), m: () => q('rlMute').click() }[e.key];
    if (act) { e.preventDefault(); e.stopImmediatePropagation(); act(); }
  };
  document.addEventListener('keydown', rl.onKey, true);

  rlCtrlSync();
  list.children[start].scrollIntoView({ block: 'start' });
  rlSetCur(start);
}

const rlVid = () => (rl && rl.cur >= 0 ? document.getElementById('rlList')?.children[rl.cur]?.querySelector('video') : null);
function rlGo(dir) {
  if (!rl) return;
  const secs = document.getElementById('rlList').children, k = rl.cur < 0 ? rl.vids.length : rl.cur;
  secs[Math.min(secs.length - 1, Math.max(0, k + dir))]?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// Phủ kín khi tỉ lệ video gần tỉ lệ khung, không thì giữ trọn khung trên nền mờ; video ngang trên màn dọc ⇒ nút Xem ngang
function rlFit(sec, v) {
  if (!v.videoWidth || !sec.clientHeight) return;
  const r = (v.videoWidth / v.videoHeight) / (sec.clientWidth / sec.clientHeight);
  const tol = sec.clientHeight > sec.clientWidth ? 0.25 : 0.07;
  sec.classList.toggle('cover', r > 1 / (1 + tol) && r < 1 + tol);
  sec.classList.toggle('wide', !rl?.land && v.videoWidth > v.videoHeight * 1.1 && sec.clientHeight > sec.clientWidth);
  sec.style.setProperty('--vh', Math.min(sec.clientHeight, sec.clientWidth * v.videoHeight / v.videoWidth) + 'px');
  if (rl?.land && +sec.dataset.k === rl.cur && v.videoWidth < v.videoHeight) rlLand(false);
}
function rlLand(on) {
  if (!rl || rl.land === on) return;
  rl.land = on;
  document.getElementById('rlRoot').classList.toggle('land', on);
  rl.onResize();
  if (rl.cur >= 0) document.getElementById('rlList').children[rl.cur].scrollIntoView({ block: 'start' });
}
// Nền mờ: vẽ 1 khung hình 24px (proxy trả CORS * ⇒ canvas không bị "bẩn"; lỗi thì để nền xám)
function rlBg(sec, v) {
  try {
    const c = document.createElement('canvas');
    c.width = c.height = 24;
    c.getContext('2d').drawImage(v, 0, 0, 24, 24);
    sec.querySelector('.reel-bg').style.backgroundImage = `url(${c.toDataURL('image/jpeg', 0.7)})`;
  } catch { }
}

function rlMount(sec) {
  const k = +sec.dataset.k;
  sec.innerHTML = `<div class="reel-bg"></div><video playsinline preload="none" crossorigin="anonymous"></video>
    <span class="reel-pp">${icon('play', 'fill')}</span>
    <button class="reel-land">${icon('maximize', 'sm')} Xem ngang</button>`;
  const v = sec.querySelector('video');
  v.defaultPlaybackRate = rl.rate;
  v.muted = rl.muted;
  v.onloadedmetadata = () => rlFit(sec, v);
  v.onloadeddata = () => rlBg(sec, v);
  v.ontimeupdate = () => { if (k === rl?.cur) rlTimeSync(); };
  v.onplay = () => { sec.classList.remove('paused'); if (k === rl?.cur) rlCtrlSync(); };
  v.onpause = () => { if (k === rl?.cur) { sec.classList.add('paused'); rlCtrlSync(); } };
  v.onended = () => { if (k === rl?.cur && rl.auto) rlGo(1); };
  rl.mounted.add(k);
}
function rlUnmount(sec) {
  const v = sec.querySelector('video');
  if (v) { v.pause(); v.removeAttribute('src'); v.load(); }
  sec.replaceChildren();
  sec.classList.remove('paused', 'cover', 'wide');
  sec.style.removeProperty('--vh');
  rl.mounted.delete(+sec.dataset.k);
}
// Video k thành video đang xem (k = -1: màn "Hết video") ⇒ dựng / gỡ khung, gắn / gỡ src, phát video k, dừng video khác
function rlSetCur(k) {
  if (!rl || k === rl.cur) return;
  rl.cur = k;
  const secs = document.getElementById('rlList').children;
  const c = k >= 0 ? k : rl.vids.length - 1;
  for (const j of [...rl.mounted]) if (Math.abs(j - c) > RL_KEEP) rlUnmount(secs[j]);
  // quay lại video đã nạp phụ đề: vòng dịch / đọc to đã dừng khi rời đi, track không gỡ được ⇒ dựng lại khung video
  if (k >= 0 && rl.mounted.has(k) && secs[k].querySelector('video')?._subLoad) rlUnmount(secs[k]);
  for (let j = Math.max(0, c - RL_MOUNT); j <= Math.min(rl.vids.length - 1, c + RL_MOUNT); j++) if (!rl.mounted.has(j)) rlMount(secs[j]);
  for (const j of rl.mounted) {
    const sec = secs[j], v = sec.querySelector('video');
    if (k >= 0 && Math.abs(j - k) <= 1) {
      if (!v.getAttribute('src')) { v.preload = 'auto'; v.src = mP(rl.b.src, rl.vids[j].u); }
    } else if (v.getAttribute('src') && (k < 0 || Math.abs(j - k) > 2)) {
      v.pause(); v.removeAttribute('src'); v.load();
    }
    if (j !== k && v.getAttribute('src')) { v.pause(); if (v.currentTime) v.currentTime = 0; }
    sec.classList.remove('paused');
  }
  const no = document.getElementById('rlNo');
  if (no) no.textContent = k >= 0 ? `${k + 1} / ${rl.vids.length}` : 'Hết video';
  document.getElementById('rlCtrl')?.classList.toggle('off', k < 0);
  rlTimeSync();
  rlCtrlSync();
  if (k < 0) { rlSubOff(); return; }
  irLs.set('mv-reel-' + rl.id, String(k));
  rlPlay();
  // Phụ đề Việt + đọc to (media.js mLoadSub): file Media/sub/tw_<bộ>_<số file>.vtt, chưa có ⇒ Lens dịch trực tiếp rồi lưu
  const v = rlVid();
  if (v) { M.vid = v; mLoadSub(`tw_${rl.id}_${rl.vids[k].i}`, v, { ahead: false }); }
}
// Rời video có phụ đề ⇒ thôi đọc to, các vòng dịch tự dừng khi M.vid đổi
function rlSubOff() {
  if (!M.vid || !M.vid.closest('#rlList')) return;
  M.subTts?.stop();
  M.vid = null;
}

// Phát video đang xem với tiếng / tốc độ / lặp theo lựa chọn. play() bị chặn có tiếng ⇒ để dừng, hiện nút ▶ cho chạm phát
function rlPlay() {
  const v = rlVid();
  if (!v) return;
  v.muted = rl.muted;
  v.loop = !rl.auto;
  v.playbackRate = rl.rate;
  v.play().catch((e) => {
    if (e?.name === 'NotAllowedError' && v === rlVid()) { v.closest('section')?.classList.add('paused'); rlCtrlSync(); }
  });
}
function rlToggle() { const v = rlVid(); if (!v) return; if (v.paused) rlPlay(); else v.pause(); }
function rlSetMuted(m) {
  rl.muted = m;
  irLs.set('mv-reel-muted', m ? '1' : '0');
  document.querySelectorAll('#rlList video').forEach((v) => { v.muted = m; });
  rlCtrlSync();
}
function rlCtrlSync() {
  if (!rl) return;
  const q = (s) => document.getElementById(s), v = rlVid();
  if (!q('rlPlay')) return;
  q('rlPlay').innerHTML = icon(v && !v.paused ? 'pause' : 'play', 'fill');
  q('rlMute').innerHTML = icon(rl.muted ? 'volumeX' : 'volume');
  q('rlMute').classList.toggle('on', rl.muted);
  q('rlSpeed').textContent = rl.rate.toFixed(rl.rate * 10 % 1 ? 2 : 1) + 'x';
  q('rlAuto').classList.toggle('on', rl.auto);
  if (v) v.loop = !rl.auto;
}
const rlFmt = (s) => { s = Math.floor(s || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
function rlTimeSync() {
  const v = rlVid(), t = document.getElementById('rlTime'), fill = document.querySelector('#rlSeek i');
  if (!t || rl?.seekF != null) return;
  t.textContent = `${rlFmt(v?.currentTime)} / ${rlFmt(v?.duration)}`;
  fill.style.width = v?.duration ? v.currentTime / v.duration * 100 + '%' : '0';
}

// Rời màn lướt ⇒ gỡ phím / resize, dừng + gỡ src mọi video
function rlLeave() {
  if (!rl) return;
  if (rl.onKey) document.removeEventListener('keydown', rl.onKey, true);
  if (rl.onResize) removeEventListener('resize', rl.onResize);
  rlSubOff();
  document.querySelectorAll('#rlList video').forEach((v) => { v.pause(); v.removeAttribute('src'); v.load(); });
  rl = null;
  document.documentElement.classList.remove('reading');
}
