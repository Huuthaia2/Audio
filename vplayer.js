// Trình phát video của mode Video (Kho Truyện) — chép từ Local Cinema public/player.js (2026-12-07), sửa:
//   + phát HLS (m3u8) bằng vendor/hls.min.js (Safari / iPhone phát HLS gốc), o.kind = 'hls' | 'mp4'
//   + o.onFail(): phát lỗi (link hết hạn / 403) ⇒ trả Promise<{src, kind}> link mới, player phát lại đúng chỗ (1 lần)
//   - bỏ ảnh xem trước khung hình khi rê thanh tua (Local Cinema cắt bằng ffmpeg từ file trên máy; giờ chỉ có link)
// Dùng: const p = LCPlayer.mount(boxEl, { src, kind, id, title, poster, duration, onPrev, onNext, onFail, next: {title, thumb}, T, tx })
//   → p.video (HTMLVideoElement), p.destroy()
// T(s): trả HTML <span data-tr> để app tự dịch; tx(s): trả chuỗi đã dịch (dùng cho thuộc tính title/aria).
(function () {
  'use strict';

  const ICON = {
    play: '<path d="M8 5v14l11-7z"/>',
    pause: '<path d="M6 5h4v14H6zM14 5h4v14h-4z"/>',
    prev: '<path d="M6 6h2v12H6zm3.5 6 8.5 6V6z"/>',
    next: '<path d="M16 6h2v12h-2zM6 18l8.5-6L6 6z"/>',
    vol: '<path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z"/>',
    volLow: '<path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 8v8a4.5 4.5 0 0 0 2.5-4z"/>',
    mute: '<path d="M3 9v6h4l5 5V4L7 9H3zm13.6 3 2.7-2.7-1.4-1.4-2.7 2.7-2.7-2.7-1.4 1.4 2.7 2.7-2.7 2.7 1.4 1.4 2.7-2.7 2.7 2.7 1.4-1.4z"/>',
    fs: '<path d="M5 5h5v2H7v3H5zm9 0h5v5h-2V7h-3zM5 14h2v3h3v2H5zm12 0h2v5h-5v-2h3z"/>',
    // Xoay màn hình (Material screen_rotation)
    rot: '<path d="M16.48 2.52c3.27 1.55 5.61 4.72 5.97 8.48h1.5C23.44 4.84 18.29 0 12 0l-.66.03 3.81 3.81 1.33-1.32zm-6.25-.77c-.59-.59-1.54-.59-2.12 0L1.75 8.11c-.59.59-.59 1.54 0 2.12l12.02 12.02c.59.59 1.54.59 2.12 0l6.36-6.36c.59-.59.59-1.54 0-2.12L10.23 1.75zm4.6 19.44L2.81 9.17l6.36-6.36 12.02 12.02-6.36 6.36zm-7.31.29C4.25 19.94 1.91 16.76 1.55 13H.05C.56 19.16 5.71 24 12 24l.66-.03-3.81-3.81-1.33 1.32z"/>',
    fsExit: '<path d="M8 5h2v5H5V8h3zm6 0h2v3h3v2h-5zM5 14h5v5H8v-3H5zm9 0h5v2h-3v3h-2z"/>',
    pip: '<path d="M19 11h-8v6h8zm4 8V5a2 2 0 0 0-2-2H3a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h18a2 2 0 0 0 2-2zm-2 0H3V5h18z"/>',
    theater: '<path d="M19 6H5a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2zm0 10H5V8h14z"/>',
    replay: '<path d="M12 5V1L7 6l5 5V7a6 6 0 1 1-6 6H4a8 8 0 1 0 8-8z"/>',
    // Lùi / tua tới 5 giây (mũi tên vòng + số 5; anh Thai đổi 10s ⇒ 5s 2026-12-11)
    back10: '<path d="M12 5V1L7 6l5 5V7a6 6 0 1 1-6 6H4a8 8 0 1 0 8-8z"/><text x="12" y="16.6" font-size="7.5" font-weight="700" text-anchor="middle" fill="currentColor" font-family="Arial,sans-serif">5</text>',
    fwd10: '<path d="M12 5V1l5 5-5 5V7a6 6 0 1 0 6 6h2a8 8 0 1 1-8-8z"/><text x="12" y="16.6" font-size="7.5" font-weight="700" text-anchor="middle" fill="currentColor" font-family="Arial,sans-serif">5</text>',
  };
  const svg = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICON[n]}</svg>`;
  const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 3];
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  function fmt(s) {
    if (!isFinite(s) || s < 0) s = 0;
    s = Math.floor(s);
    const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
    return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0');
  }
  const ls = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { } },
  };
  // Chế độ rạp: áp ngay từ lần trước
  if (ls.get('lc-theater', '0') === '1') document.body.classList.add('theater');
  // Toàn màn hình áp cho cả trang (documentElement) + class body.lcp-fs để CSS phóng player ra cả màn.
  // Theo dõi ở cấp module (không theo từng player) để chuyển video vẫn giữ đúng trạng thái.
  const isFs = () => !!(document.fullscreenElement || document.webkitFullscreenElement);
  const syncBodyFs = () => document.body.classList.toggle('lcp-fs', isFs());
  document.addEventListener('fullscreenchange', syncBodyFs);
  document.addEventListener('webkitfullscreenchange', syncBodyFs);
  // Nút xoay (chỉ hiện khi toàn màn hình, xem .fs-rot trong ui.css): đang dọc ⇒ khoá ngang, đang ngang ⇒ khoá dọc
  const rotateScreen = () => { const o = screen.orientation; if (o?.lock) o.lock(o.type.startsWith('landscape') ? 'portrait' : 'landscape').catch(() => { }); };
  const exitFs = () => { if (isFs()) (document.exitFullscreen || document.webkitExitFullscreen).call(document); };

  function mount(box, o) {
    const T = o.T || ((s) => s);
    const tx = o.tx || ((s) => s);
    box.innerHTML = `
      <div class="lcp lcp-paused" tabindex="-1">
        <video playsinline preload="metadata"></video>
        <div class="lcp-surface"></div>
        <div class="lcp-spinner" hidden></div>
        <div class="lcp-big">${svg('play')}</div>
        <div class="lcp-osd"></div>
        <div class="lcp-ripple left"></div><div class="lcp-ripple right"></div>
        <div class="lcp-error" hidden><div>⚠ ${T('Không phát được video')}</div><small class="lcp-err-msg"></small><button class="lcp-retry">${svg('replay')} ${T('Thử lại')}</button></div>
        <div class="lcp-next" hidden>
          <div class="lcp-next-card">
            <div class="lcp-next-label">${T('Tiếp theo sau')} <b class="lcp-next-sec">5</b>s</div>
            ${o.next ? `<div class="lcp-next-row"><img src="${o.next.thumb}" alt=""><div class="lcp-next-title">${o.next.titleHtml || ''}</div></div>` : ''}
            <svg class="lcp-ring" viewBox="0 0 40 40"><circle cx="20" cy="20" r="17"/></svg>
            <div class="lcp-next-btns"><button class="lcp-next-cancel">${T('Huỷ')}</button><button class="lcp-next-go">${svg('next')} ${T('Phát ngay')}</button></div>
          </div>
        </div>
        <div class="lcp-help" hidden>
          <div class="lcp-help-card">
            <h3>${T('Phím tắt')}</h3>
            <dl>
              <dt>Space / K</dt><dd>${T('Phát / tạm dừng')}</dd>
              <dt>← / →</dt><dd>${T('Tua 5 giây')}</dd>
              <dt>J / L</dt><dd>${T('Tua 10 giây')}</dd>
              <dt>↑ / ↓</dt><dd>${T('Âm lượng')}</dd>
              <dt>M</dt><dd>${T('Tắt tiếng')}</dd>
              <dt>F</dt><dd>${T('Toàn màn hình')}</dd>
              <dt>T</dt><dd>${T('Chế độ rạp')}</dd>
              <dt>I</dt><dd>${T('Cửa sổ nổi')}</dd>
              <dt>0 – 9</dt><dd>${T('Nhảy tới 0% – 90%')}</dd>
              <dt>&lt; / &gt;</dt><dd>${T('Giảm / tăng tốc độ')}</dd>
              <dt>, / .</dt><dd>${T('Lùi / tiến 1 khung hình (khi dừng)')}</dd>
              <dt>Shift + N / P</dt><dd>${T('Video tiếp theo / trước')}</dd>
              <dt>${T('Chạm 2 lần')}</dt><dd>${T('Tua ±10 giây (điện thoại)')}</dd>
            </dl>
          </div>
        </div>
        <div class="lcp-bar">
          <div class="lcp-progress">
            <div class="lcp-track"><div class="lcp-buf"></div><div class="lcp-hover"></div><div class="lcp-played"></div></div>
            <div class="lcp-knob"></div>
            <div class="lcp-preview" hidden><img alt=""><span></span></div>
          </div>
          <div class="lcp-ctrls">
            ${o.onPrev ? `<button class="lcp-btn lcp-prev" title="${tx('Video trước')} (Shift+P)">${svg('prev')}</button>` : ''}
            <button class="lcp-btn lcp-play" title="${tx('Phát')} (K)">${svg('play')}</button>
            ${o.onNext ? `<button class="lcp-btn lcp-nextbtn" title="${tx('Video tiếp theo')} (Shift+N)">${svg('next')}</button>` : ''}
            <div class="lcp-vol">
              <button class="lcp-btn lcp-mute" title="${tx('Tắt tiếng')} (M)">${svg('vol')}</button>
              <input class="lcp-vol-range" type="range" min="0" max="1" step="0.01" aria-label="${tx('Âm lượng')}">
            </div>
            <span class="lcp-time"><span class="lcp-cur">0:00</span> / <span class="lcp-dur">${fmt(o.duration)}</span></span>
            <span class="lcp-spacer"></span>
            <!-- 2 nút tua nằm bên PHẢI (anh Thai chốt 2026-11-06) -->
            <button class="lcp-btn lcp-back10" title="${tx('Lùi 5 giây')}">${svg('back10')}</button>
            <button class="lcp-btn lcp-fwd10" title="${tx('Tua tới 5 giây')}">${svg('fwd10')}</button>
            <div class="lcp-q-wrap">
              <span class="lcp-res" hidden></span>
              <div class="lcp-menu lcp-qmenu" hidden></div>
            </div>
            <div class="lcp-speed-wrap">
              <button class="lcp-btn lcp-speed" title="${tx('Tốc độ phát')}">1x</button>
              <div class="lcp-menu" hidden>${SPEEDS.map((s) => `<button data-rate="${s}">${s === 1 ? tx('Bình thường') : s + 'x'}</button>`).join('')}</div>
            </div>
            <button class="lcp-btn lcp-pip" title="${tx('Cửa sổ nổi')} (I)">${svg('pip')}</button>
            <button class="lcp-btn lcp-theater" title="${tx('Chế độ rạp')} (T)">${svg('theater')}</button>
            <button class="lcp-btn lcp-rot fs-rot" title="${tx('Xoay màn hình')}">${svg('rot')}</button>
            <button class="lcp-btn lcp-fs" title="${tx('Toàn màn hình')} (F)">${svg('fs')}</button>
          </div>
        </div>
      </div>`;

    const root = box.querySelector('.lcp');
    const video = root.querySelector('video');
    const $ = (s) => root.querySelector(s);
    const el = {
      play: $('.lcp-play'), big: $('.lcp-big'), mute: $('.lcp-mute'), vol: $('.lcp-vol-range'),
      cur: $('.lcp-cur'), dur: $('.lcp-dur'), prog: $('.lcp-progress'), played: $('.lcp-played'), buf: $('.lcp-buf'),
      hover: $('.lcp-hover'), knob: $('.lcp-knob'), pv: $('.lcp-preview'), pvImg: $('.lcp-preview img'), pvTime: $('.lcp-preview span'),
      speed: $('.lcp-speed'), menu: $('.lcp-menu'), pip: $('.lcp-pip'), fs: $('.lcp-fs'), osd: $('.lcp-osd'),
      spinner: $('.lcp-spinner'), surface: $('.lcp-surface'), error: $('.lcp-error'), next: $('.lcp-next'), help: $('.lcp-help'),
    };
    const timers = new Set();
    const later = (fn, ms) => { const id = setTimeout(() => { timers.delete(id); fn(); }, ms); timers.add(id); return id; };
    const cancel = (id) => { clearTimeout(id); timers.delete(id); };
    const dur = () => (isFinite(video.duration) && video.duration) || o.duration || 0;

    // ---- Cài đặt nhớ từ lần trước ----
    const rate = +ls.get('lc-rate', 1) || 1;
    video.volume = clamp(+ls.get('lc-vol', 1), 0, 1);
    video.muted = ls.get('lc-muted', '0') === '1';
    video.defaultPlaybackRate = video.playbackRate = rate;
    if (o.poster) video.poster = o.poster;
    // ---- Nạp nguồn: mp4 ⇒ src thẳng; HLS ⇒ hls.js (không có MSE, vd iPhone cũ ⇒ HLS gốc) ----
    let hls = null;
    // Segment = ảnh PNG giả + MPEG-TS ghép sau (pornavhd, tải thẳng tiktokcdn — server chế độ 'hlsjs-seg') ⇒ cắt tới hết
    // chunk IEND (+4 byte CRC) trước khi đưa hls.js. Segment không bắt đầu bằng chữ ký PNG ⇒ để nguyên.
    function pngStrip(d) {
      const u = d instanceof ArrayBuffer && d.byteLength > 16 ? new Uint8Array(d, 0, Math.min(d.byteLength, 65536)) : null;
      if (u && u[0] === 0x89 && u[1] === 0x50 && u[2] === 0x4e && u[3] === 0x47) {
        for (let i = 8; i < u.length - 8; i++) {
          if (u[i] === 0x49 && u[i + 1] === 0x45 && u[i + 2] === 0x4e && u[i + 3] === 0x44) return d.slice(i + 8);
        }
      }
      return d;
    }
    function pngStripLoader() {
      return class extends Hls.DefaultConfig.loader {
        load(ctx, cfg, cbs) {
          super.load(ctx, cfg, Object.assign({}, cbs, {
            onSuccess(res, stats, c, net) { res.data = pngStrip(res.data); cbs.onSuccess(res, stats, c, net); },
          }));
        }
      };
    }
    // Bộ tải đoạn phim (2026-12-24, anh Thai: "xem hết đoạn đã tải thì đứng chờ"). hls.js tải TỪNG đoạn một và chờ 1 đoạn treo tới
    // 120s; CDN (đo thật ở pat) lâu lâu treo 1 đoạn 8–20s trong khi đoạn khác chỉ ~0,5s ⇒ phim đứng. Cách sửa:
    //   - đoạn hls.js cần + SEG_AHEAD đoạn kế tải song song (đoạn tải trước giữ trong `ahead`, hls.js hỏi tới là có)
    //     CHỈ khi đã đệm sẵn ≥ SEG_SAFE giây: đệm ít mà chia mạng ⇒ đoạn đang cần về chậm ⇒ hls.js hạ độ phân giải (đo thật: tụt 240p)
    //     Phim 1 độ phân giải ⇒ không có gì để hạ ⇒ luôn tải trước (2026-12-25, huangguoai: đoạn dài 8,3s, phát chút là đệm < SEG_SAFE
    //     ⇒ không bao giờ tải trước, xem hết đoạn 1 lại đứng chờ đoạn 2)
    //   - đoạn hls.js đang chờ mà SEG_STALL ms không thêm byte nào ⇒ mở thêm 1 kết nối tải song song, cái nào xong trước thì dùng.
    //     KHÔNG huỷ kết nối cũ: Wi-Fi của A10 lúc yếu 3–7s mới có byte đầu, huỷ là mất công chờ từ đầu
    const SEG_AHEAD = 2, SEG_STALL = 4000, SEG_TRIES = 4, SEG_SAFE = 8;
    function segLoader(getHls) {
      const ahead = new Map(); // khoá đoạn ⇒ lượt tải trước
      let rx = 0;              // tổng byte đã nhận của mọi luồng (tính tốc độ mạng chung cho việc tự chọn độ phân giải)
      const keyOf = (url, a, b) => url + '|' + (a || 0) + '-' + (b || 0);
      function fetchSeg(url, a, b) {
        const job = { stats: null, onEnd: null, end: null, t0: performance.now(), first: 0, loaded: 0, total: 0, tries: 0 };
        const live = new Map(); // kết nối đang tải (tối đa 2) ⇒ số byte đã nhận
        let timer = 0, rxAt = job.t0; // rxAt: lúc nhận byte gần nhất
        const sync = () => { const s = job.stats; if (s) { s.loading.start = job.t0; s.loading.first = job.first; s.loaded = job.loaded; s.total = job.total; s.retry = Math.max(0, job.tries - 1); } };
        const kill = (x) => { live.delete(x); x.onprogress = x.onload = x.onerror = null; x.abort(); };
        const drop = () => { clearTimeout(timer); [...live.keys()].forEach(kill); };
        const finish = (r) => { drop(); job.end = r; if (job.onEnd) job.onEnd(r); };
        const arm = () => { clearTimeout(timer); timer = setTimeout(stalled, Math.max(0, rxAt + SEG_STALL * job.tries - performance.now())); };
        function stalled() {
          if (!job.onEnd) return; // đoạn tải trước, chưa ai chờ ⇒ cứ để tải tiếp; hls.js hỏi tới thì need() xét lại
          if (job.tries >= SEG_TRIES) { finish({ timeout: true }); return; }
          if (live.size > 1) kill([...live].sort((p, q) => p[1] - q[1])[0][0]); // bỏ kết nối nhận được ít nhất
          start();
        }
        function start() {
          job.tries++; rxAt = performance.now();
          const t0 = rxAt, rx0 = rx, x = new XMLHttpRequest();
          let first = 0;
          live.set(x, 0);
          const got = (n) => {
            const old = live.get(x);
            if (!first) first = performance.now();
            if (n > old) { rx += n - old; live.set(x, n); rxAt = performance.now(); }
            if (n > job.loaded) { job.loaded = n; job.t0 = t0; job.first = first; }
          };
          x.open('GET', url, true);
          x.responseType = 'arraybuffer';
          if (b) x.setRequestHeader('Range', 'bytes=' + a + '-' + (b - 1));
          x.onprogress = (e) => { got(e.loaded); if (e.lengthComputable) job.total = e.total; sync(); arm(); };
          const bad = (r) => { live.delete(x); if (!live.size) finish(r); }; // còn kết nối kia ⇒ chờ nó
          x.onerror = () => bad({ code: 0, text: 'network' });
          x.onload = () => {
            if (x.status < 200 || x.status >= 300 || !x.response) { bad({ code: x.status, text: x.statusText }); return; }
            got(x.response.byteLength); job.total = job.loaded;
            // nhiều luồng chia nhau đường truyền ⇒ co thời gian lại theo phần của đoạn này, không thì hls.js tưởng mạng chậm mà hạ độ phân giải
            const now = performance.now(), share = Math.min(1, job.loaded / Math.max(1, rx - rx0));
            finish({ data: x.response, url: x.responseURL || url, code: x.status, ms: Math.max(1, (now - first) * share), wait: Math.min(SEG_STALL, first - t0) }); // chờ lâu hơn ⇒ hls.js hạ độ phân giải oan
          };
          x.send(); sync(); arm();
        }
        job.need = (cb) => { job.onEnd = cb; arm(); };
        job.abort = () => { job.onEnd = null; drop(); };
        start();
        job.sync = sync;
        return job;
      }
      function prefetch(frag) {
        const h = getHls(), d = h && h.levels[frag.level] && h.levels[frag.level].details;
        const i = d ? d.fragments.indexOf(frag) : -1;
        const buf = h && h.mainForwardBufferInfo;
        const want = new Map(i < 0 || !buf || (h.levels.length > 1 && buf.len < SEG_SAFE) ? [] : d.fragments.slice(i + 1, i + 1 + SEG_AHEAD).filter((f) => f.url && !f.gap)
          .map((f) => [keyOf(f.url, f.byteRangeStartOffset, f.byteRangeEndOffset), f]));
        for (const [k, j] of ahead) if (!want.has(k)) { j.abort(); ahead.delete(k); } // đã tua / đổi mức / sắp hết đệm
        for (const [k, f] of want) if (!ahead.has(k)) ahead.set(k, fetchSeg(f.url, f.byteRangeStartOffset, f.byteRangeEndOffset));
      }
      const Loader = class {
        constructor() {
          this.context = null; this.job = null;
          this.stats = { aborted: false, loaded: 0, retry: 0, total: 0, chunkCount: 0, bwEstimate: 0, loading: { start: 0, first: 0, end: 0 }, parsing: { start: 0, end: 0 }, buffering: { start: 0, first: 0, end: 0 } };
        }
        load(ctx, cfg, cbs) {
          this.context = ctx;
          const st = this.stats, f = ctx.frag, k = keyOf(ctx.url, ctx.rangeStart, ctx.rangeEnd);
          let job = ahead.get(k);
          ahead.delete(k);
          if (job && job.end && !job.end.data) job = null; // tải trước bị lỗi ⇒ tải lại
          job = this.job = job || fetchSeg(ctx.url, ctx.rangeStart, ctx.rangeEnd);
          job.stats = st; job.sync();
          const done = (r) => {
            if (this.job !== job) return;
            this.job = null;
            if (r.timeout) { cbs.onTimeout(st, ctx, null); return; }
            if (!r.data) { cbs.onError({ code: r.code, text: r.text }, ctx, null, st); return; }
            const now = performance.now();
            st.loading.end = now; st.loading.first = now - r.ms; st.loading.start = st.loading.first - r.wait;
            cbs.onSuccess({ url: r.url, data: pngStrip(r.data), code: r.code }, st, ctx, null);
          };
          if (job.end) Promise.resolve(job.end).then(done); else job.need(done);
          if (f && f.type === 'main' && typeof f.sn === 'number') prefetch(f);
        }
        abort() { if (this.job) { this.stats.aborted = true; this.job.abort(); this.job = null; } }
        destroy() { this.abort(); this.context = null; }
        getCacheAge() { return null; }
        getResponseHeader() { return null; }
      };
      Loader.clear = () => { ahead.forEach((j) => j.abort()); ahead.clear(); };
      return Loader;
    }
    // Danh sách mức có thể trộn nhiều kiểu nén (nguồn pat: H.264 = TS, tiếng + hình 2 bộ đệm; AV1 / H.265 = mp4, chung 1 bộ đệm).
    // hls.js nhảy từ kiểu này sang kiểu kia ⇒ "audio SourceBuffer does not exist" ⇒ phim đứng ⇒ chỉ giữ 1 kiểu, ưu tiên H.264.
    // Gọi trong MANIFEST_PARSED (chưa tải đoạn nào), TRƯỚC khi chọn mức.
    function oneCodec(h) {
      const fam = (l) => { const c = (l.videoCodec || '').slice(0, 4); return c === 'avc3' ? 'avc1' : c === 'hev1' ? 'hvc1' : c; };
      const all = h.levels.map(fam), keep = all.includes('avc1') ? 'avc1' : all.find(Boolean);
      for (let i = all.length - 1; i >= 0; i--) if (all[i] && all[i] !== keep) h.removeLevel(i);
    }
    // Lỗi giải mã / bộ đệm ⇒ mở lại đúng giây đang xem (recoverMediaError() của hls.js đưa phim về 0 giây). Quá 3 lần / phút ⇒ báo lỗi.
    let mediaErrs = [];
    function reopen(msg) {
      const now = Date.now(), at = video.currentTime || lastGoodTime, paused = video.paused;
      mediaErrs = [...mediaErrs.filter((t) => now - t < 60e3), now];
      if (mediaErrs.length > 3) { fail(msg); return; }
      load(o.src, o.kind, at);
      if (paused) video.pause();
    }
    function load(src, kind, at) {
      if (hls) { hls.destroy(); hls = null; }
      el.error.hidden = true;
      // Ưu tiên hls.js kể cả khi trình duyệt phát HLS gốc (Chrome mới, Safari): HLS gốc tự chọn mức, mở ở 240–360p, không cho chọn
      if (kind === 'hls' && window.Hls && Hls.isSupported()) {
        // abrEwmaDefaultEstimate mặc định 500 kbps ⇒ luôn mở ở 240–360p rồi leo rất chậm (qua proxy máy càng chậm) ⇒ đoán 8 Mbps
        // maxBufferLength 90: nguồn không ghi bitrate (1 mức) thì hls.js chỉ giữ sẵn đúng số giây này ⇒ nâng 240 ở MANIFEST_PARSED
        // (huangguoai ~1 Mbps ⇒ ~30 MB): lúc mạng tốt tải dư, Wi-Fi của A10 yếu một lúc vẫn còn phim để xem
        const segs = segLoader(() => hls);
        hls = new Hls({ maxBufferLength: 90, startPosition: at > 0 ? at : -1, abrEwmaDefaultEstimate: 8e6, fLoader: segs });
        hls.on(Hls.Events.DESTROYING, segs.clear);
        hls.on(Hls.Events.MANIFEST_PARSED, () => { oneCodec(hls); if (hls.levels.length < 2) hls.config.maxBufferLength = 240; const i = qIndex(); if (i >= 0) hls.currentLevel = hls.startLevel = i; });
        hls.on(Hls.Events.LEVEL_SWITCHED, () => showRes());
        hls.on(Hls.Events.ERROR, (_, d) => {
          if (!d.fatal) return;
          if (d.type === Hls.ErrorTypes.MEDIA_ERROR) { reopen(d.details); return; }
          fail(d.response && d.response.code ? 'HTTP ' + d.response.code : d.details);
        });
        hls.loadSource(/\/m\?s=/.test(src) ? src + '&d=1' : src); // d=1: báo server player là hls.js ⇒ nguồn DIRECT_HLS='hlsjs' tải thẳng CDN
        hls.attachMedia(video);
      } else {
        video.src = src;
        if (at > 0) video.addEventListener('loadedmetadata', () => { video.currentTime = at; }, { once: true });
      }
      video.play().catch(() => { /* bị chặn autoplay → hiện nút play to */ });
    }
    // Lỗi phát: thử lấy link mới 1 lần (o.onFail) rồi mới hiện hộp lỗi
    let refetched = false;
    function fail(msg) {
      hideSpin();
      if (o.onFail && !refetched) {
        refetched = true;
        el.spinner.hidden = false;
        o.onFail().then((r) => {
          if (!r || !r.src) { showErr(msg); return; }
          o.src = r.src; o.kind = r.kind || o.kind;
          load(o.src, o.kind, lastGoodTime);
        }).catch(() => showErr(msg));
        return;
      }
      showErr(msg);
    }
    function showErr(msg) { el.spinner.hidden = true; $('.lcp-err-msg').textContent = msg || ''; el.error.hidden = false; }

    // ---- OSD (thông báo giữa màn hình) ----
    function osd(html) {
      el.osd.innerHTML = html;
      el.osd.classList.remove('show'); void el.osd.offsetWidth; el.osd.classList.add('show');
    }

    // ---- Tự ẩn thanh điều khiển ----
    let idleT = null, menuOpen = false, dragging = false;
    function wake() {
      root.classList.remove('lcp-idle');
      if (idleT) cancel(idleT);
      idleT = later(() => { if (!video.paused && !dragging && !menuOpen) root.classList.add('lcp-idle'); }, 4000);
    }
    // Chỉ chuột thật: chạm trên điện thoại cũng bắn mousemove giả ⇒ wake() rồi lượt chạm 300ms sau thấy "đang hiện" ⇒ ẩn ngay
    root.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse') wake(); });
    root.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse' && !video.paused && !menuOpen) root.classList.add('lcp-idle'); });
    // Cảm ứng bấm nút trên thanh điều khiển ⇒ giữ thanh hiện thêm 4s
    root.addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse' && !el.surface.contains(e.target)) wake(); });

    // ---- Phát / dừng ----
    function togglePlay() {
      if (video.paused || video.ended) video.play().catch(() => { }); else video.pause();
    }
    function syncPlay() {
      const paused = video.paused;
      root.classList.toggle('lcp-paused', paused);
      el.play.innerHTML = svg(paused ? 'play' : 'pause');
      el.play.title = tx(paused ? 'Phát' : 'Tạm dừng') + ' (K)';
      if (paused) root.classList.remove('lcp-idle'); else wake();
    }
    video.addEventListener('play', syncPlay);
    video.addEventListener('pause', syncPlay);
    el.play.onclick = togglePlay;
    el.big.onclick = togglePlay;

    // Chuột: click = phát/dừng, double-click = toàn màn hình (hoàn lại lần click thứ 1)
    // Cảm ứng: chạm 1 lần = hiện/ẩn điều khiển; chạm 2+ lần nhanh ở 2 bên = tua ±5s (cộng dồn), ở giữa = phát/dừng
    let lastPointer = 'mouse', lastTap = 0, tapT = null, rippleSum = 0, rippleT = null;
    el.surface.addEventListener('pointerdown', (e) => { lastPointer = e.pointerType; });
    el.surface.addEventListener('click', () => { if (lastPointer === 'mouse') togglePlay(); });
    el.surface.addEventListener('dblclick', () => { if (lastPointer === 'mouse') { togglePlay(); toggleFs(); } });
    el.surface.addEventListener('pointerup', (e) => {
      if (e.pointerType === 'mouse') return;
      const r = el.surface.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width;
      const now = Date.now();
      if (now - lastTap < 300) {
        if (tapT) cancel(tapT);
        lastTap = now;
        if (x < 0.35) ripple('left', -5); else if (x > 0.65) ripple('right', 5); else togglePlay();
        return;
      }
      lastTap = now;
      tapT = later(() => {
        if (root.classList.contains('lcp-idle') || video.paused) wake();
        else root.classList.add('lcp-idle');
      }, 300);
    });
    function ripple(side, sec) {
      seek(video.currentTime + sec, false);
      const r = $('.lcp-ripple.' + side);
      rippleSum = (Math.sign(rippleSum) === Math.sign(sec) ? rippleSum : 0) + sec;
      r.textContent = (rippleSum > 0 ? '» +' : '« ') + rippleSum + 's';
      r.classList.remove('show'); void r.offsetWidth; r.classList.add('show');
      if (rippleT) cancel(rippleT);
      rippleT = later(() => { rippleSum = 0; }, 700);
    }

    // ---- Thời gian / thanh tiến trình ----
    function setPlayed(f) {
      el.played.style.width = f * 100 + '%';
      el.knob.style.left = f * 100 + '%';
    }
    function syncTime() {
      const d = dur();
      if (!dragging) setPlayed(d ? video.currentTime / d : 0);
      el.cur.textContent = fmt(video.currentTime);
      el.dur.textContent = fmt(d);
    }
    function syncBuffered() {
      const d = dur(), b = video.buffered, t = video.currentTime;
      let end = 0;
      for (let i = 0; i < b.length; i++) if (b.start(i) <= t + 1) end = Math.max(end, b.end(i));
      el.buf.style.width = d ? clamp(end / d, 0, 1) * 100 + '%' : '0';
    }
    video.addEventListener('timeupdate', syncTime);
    video.addEventListener('durationchange', syncTime);
    video.addEventListener('progress', syncBuffered);
    video.addEventListener('seeked', syncBuffered);

    function seek(t, show = true) {
      const d = dur();
      t = clamp(t, 0, d ? d - 0.1 : Infinity);
      const delta = t - video.currentTime;
      video.currentTime = t;
      syncTime();
      if (show) osd(`${delta < 0 ? '« ' : '» '}${fmt(t)}`);
    }

    const posAt = (x) => { const r = el.prog.getBoundingClientRect(); const f = clamp((x - r.left) / r.width, 0, 1); return { f, t: f * dur(), r }; };
    // Kéo thanh tua: chỉ cập nhật giao diện khi kéo, thả tay mới tua thật (tránh Drive phải tải dồn dập)
    el.prog.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      dragging = true;
      root.classList.add('lcp-drag');
      el.prog.setPointerCapture(e.pointerId);
      const { f } = posAt(e.clientX); setPlayed(f); preview(e);
    });
    el.prog.addEventListener('pointermove', (e) => {
      preview(e);
      if (dragging) setPlayed(posAt(e.clientX).f);
    });
    const endDrag = (e) => {
      if (!dragging) return;
      dragging = false;
      root.classList.remove('lcp-drag');
      seek(posAt(e.clientX).t, false);
      if (e.pointerType !== 'mouse') hidePreview();
      wake();
    };
    el.prog.addEventListener('pointerup', endDrag);
    el.prog.addEventListener('pointercancel', endDrag);
    el.prog.addEventListener('pointerleave', () => { if (!dragging) hidePreview(); });

    // Xem trước khung hình (server cắt bằng ffmpeg, làm tròn 5s, có cache)
    let pvT = null, pvKey = -1;
    el.pvImg.onload = () => el.pvImg.classList.add('on');
    el.pvImg.onerror = () => { el.pvImg.classList.remove('on'); pvKey = -1; };
    function preview(e) {
      const { f, t, r } = posAt(e.clientX);
      el.pv.hidden = false;
      el.hover.style.width = f * 100 + '%';
      const half = (el.pv.offsetWidth || 160) / 2;
      el.pv.style.left = clamp(f * r.width, half, r.width - half) + 'px';
      el.pvTime.textContent = fmt(t);
      if (!o.frameUrl || !dur()) return; // không có ảnh khung hình (chỉ có link) ⇒ chỉ hiện giờ
      const key = Math.round(t / 5) * 5;
      if (key === pvKey) return;
      if (pvT) cancel(pvT);
      pvT = later(() => { pvKey = key; el.pvImg.src = o.frameUrl(key); }, 150);
    }
    function hidePreview() { el.pv.hidden = true; el.hover.style.width = '0'; if (pvT) cancel(pvT); }

    // ---- Âm lượng ----
    function syncVol() {
      const v = video.muted ? 0 : video.volume;
      el.vol.value = v;
      el.vol.style.setProperty('--v', v * 100 + '%');
      el.mute.innerHTML = svg(v === 0 ? 'mute' : v < 0.5 ? 'volLow' : 'vol');
      el.mute.title = tx(video.muted ? 'Bật tiếng' : 'Tắt tiếng') + ' (M)';
      ls.set('lc-vol', video.volume);
      ls.set('lc-muted', video.muted ? '1' : '0');
    }
    video.addEventListener('volumechange', syncVol);
    el.mute.onclick = () => { video.muted = !video.muted; if (!video.muted && video.volume === 0) video.volume = 0.5; };
    el.vol.oninput = () => { video.volume = +el.vol.value; video.muted = +el.vol.value === 0; };
    $('.lcp-vol').addEventListener('wheel', (e) => { e.preventDefault(); changeVol(e.deltaY < 0 ? 0.05 : -0.05); }, { passive: false });
    function changeVol(d) {
      video.muted = false;
      video.volume = clamp(Math.round((video.volume + d) * 100) / 100, 0, 1);
      osd(`${svg(video.volume === 0 ? 'mute' : 'vol')} ${Math.round(video.volume * 100)}%`);
    }
    syncVol();

    // ---- Tốc độ ----
    function syncRate() {
      const r = video.playbackRate;
      el.speed.textContent = r + 'x';
      el.menu.querySelectorAll('[data-rate]').forEach((b) => b.classList.toggle('active', +b.dataset.rate === r));
      ls.set('lc-rate', r);
    }
    function setRate(r) { video.playbackRate = video.defaultPlaybackRate = r; osd(r + 'x'); }
    video.addEventListener('ratechange', syncRate);
    el.speed.onclick = (e) => { e.stopPropagation(); menuOpen = el.menu.hidden; el.menu.hidden = !menuOpen; };
    el.menu.onclick = (e) => { const b = e.target.closest('[data-rate]'); if (!b) return; setRate(+b.dataset.rate); el.menu.hidden = true; menuOpen = false; wake(); };
    const closeMenu = (e) => { if (!e.target.closest('.lcp-speed-wrap')) { el.menu.hidden = true; menuOpen = false; } };
    document.addEventListener('click', closeMenu);
    syncRate();

    // ---- PiP / chế độ rạp / toàn màn hình ----
    if (!document.pictureInPictureEnabled) el.pip.remove();
    function togglePip() {
      if (!document.pictureInPictureEnabled) return;
      if (document.pictureInPictureElement) document.exitPictureInPicture().catch(() => { });
      else video.requestPictureInPicture().catch(() => { });
    }
    el.pip.onclick = togglePip;

    function toggleTheater() {
      const on = document.body.classList.toggle('theater');
      ls.set('lc-theater', on ? '1' : '0');
      osd(tx(on ? 'Chế độ rạp' : 'Chế độ thường'));
    }
    $('.lcp-theater').onclick = toggleTheater;

    // Toàn màn hình áp cho cả trang ⇒ tự chuyển sang video tiếp theo vẫn giữ toàn màn hình
    // (player mới thay player cũ trong DOM, documentElement vẫn đang fullscreen)
    function syncFs() {
      const on = isFs();
      el.fs.innerHTML = svg(on ? 'fsExit' : 'fs');
      el.fs.title = tx(on ? 'Thoát toàn màn hình' : 'Toàn màn hình') + ' (F)';
    }
    function toggleFs() {
      if (isFs()) { exitFs(); return; }
      const de = document.documentElement;
      const req = de.requestFullscreen || de.webkitRequestFullscreen;
      if (req) {
        Promise.resolve(req.call(de)).then(() => {
          // Điện thoại: video ngang thì xoay ngang luôn
          if (video.videoWidth > video.videoHeight && screen.orientation?.lock) screen.orientation.lock('landscape').catch(() => { });
        }).catch(() => { });
      } else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen(); // iOS Safari
    }
    el.fs.onclick = toggleFs;
    $('.lcp-rot').onclick = rotateScreen;
    document.addEventListener('fullscreenchange', syncFs);
    document.addEventListener('webkitfullscreenchange', syncFs);
    syncFs();

    // ---- Chờ tải (Drive) / lỗi ----
    let spinT = null;
    video.addEventListener('waiting', () => { if (spinT) cancel(spinT); spinT = later(() => { el.spinner.hidden = false; }, 300); });
    const hideSpin = () => { if (spinT) cancel(spinT); el.spinner.hidden = true; };
    ['playing', 'canplay', 'seeked', 'pause'].forEach((ev) => video.addEventListener(ev, hideSpin));
    let lastGoodTime = 0;
    video.addEventListener('timeupdate', () => { if (video.currentTime > 0) lastGoodTime = video.currentTime; });
    video.addEventListener('error', () => {
      if (hls || !video.getAttribute('src')) return; // HLS báo lỗi qua hls.js; src rỗng = đang huỷ
      const code = video.error && video.error.code;
      fail({ 2: tx('Mất kết nối (trang nguồn chặn / máy chưa bật server?)'), 3: tx('Lỗi giải mã video'), 4: tx('Link hỏng hoặc định dạng không hỗ trợ') }[code] || '');
    });
    $('.lcp-retry').onclick = () => {
      refetched = false; // bấm Thử lại ⇒ cho lấy link mới thêm 1 lần
      load(o.src, o.kind, lastGoodTime);
    };

    // ---- Hết video → đếm ngược phát tiếp ----
    let nextIv = null;
    function stopNext() { if (nextIv) { clearInterval(nextIv); nextIv = null; } el.next.hidden = true; }
    function startNext() {
      if (!o.onNext || !o.next || (o.canNext && !o.canNext())) return; // canNext: trang xem chặn (vd hẹn giờ "hết video này")
      let left = 5;
      el.next.hidden = false;
      const sec = $('.lcp-next-sec');
      sec.textContent = left;
      const ring = $('.lcp-ring');
      ring.classList.remove('run'); void ring.getBoundingClientRect(); ring.classList.add('run');
      nextIv = setInterval(() => {
        left--;
        sec.textContent = left;
        if (left <= 0) { stopNext(); o.onNext(); }
      }, 1000);
    }
    video.addEventListener('ended', startNext);
    video.addEventListener('play', stopNext);
    $('.lcp-next-cancel').onclick = stopNext;
    $('.lcp-next-go').onclick = () => { stopNext(); o.onNext(); };
    // Độ phân giải của file (chỉ hiển thị, không nén lại) — tính theo cạnh dài để video dọc / màn rộng 21:9 vẫn ra đúng mức
    const resEl = $('.lcp-res');
    function showRes() {
      const w = video.videoWidth, h = video.videoHeight;
      if (!w || !h) { resEl.hidden = true; return; }
      const long = Math.max(w, h);
      const label = long >= 3800 ? '4K' : long >= 2500 ? '1440p' : long >= 1900 ? '1080p' : long >= 1260 ? '720p'
        : long >= 840 ? '480p' : long >= 620 ? '360p' : Math.min(w, h) + 'p';
      resEl.textContent = label;
      resEl.classList.toggle('hd', long >= 1260);
      resEl.classList.toggle('pick', qHeights().length > 1);
      resEl.title = `${tx('Độ phân giải')}: ${w} × ${h}` + (qHeights().length > 1 ? ` — ${tx('bấm để chọn')}` : '');
      resEl.hidden = false;
    }
    video.addEventListener('loadedmetadata', showRes);
    video.addEventListener('resize', showRes); // HLS đổi mức chất lượng giữa chừng ⇒ kích thước khung đổi
    // Chọn độ phân giải (chỉ HLS phát bằng hls.js có nhiều mức; Safari HLS gốc tự chọn). Lưu lựa chọn cho mọi video.
    const qMenu = $('.lcp-qmenu');
    const qHeights = () => hls ? [...new Set(hls.levels.map((l) => l.height).filter(Boolean))].sort((a, b) => b - a) : [];
    function qIndex() { // 'auto' ⇒ -1; khoá mức ⇒ mức cao nhất không vượt mức đã chọn
      const want = +ls.get('lc-q', 0);
      if (!want || !hls) return -1;
      let best = -1;
      hls.levels.forEach((l, i) => { if (l.height <= want && (best < 0 || l.height > hls.levels[best].height)) best = i; });
      return best;
    }
    resEl.onclick = (e) => {
      e.stopPropagation();
      const hs = qHeights(), cur = +ls.get('lc-q', 0);
      // Như mọi player: bấm luôn mở menu; video chỉ có 1 mức (mp4, HLS 1 luồng) ⇒ menu ghi rõ chỉ có mức đó
      qMenu.innerHTML = hs.length > 1
        ? [[0, tx('Tự động')], ...hs.map((h) => [h, h + 'p'])].map(([h, l]) => `<button data-q="${h}" class="${h === cur ? 'active' : ''}">${l}</button>`).join('')
        : `<button class="active" data-q-only>${resEl.textContent}</button><div class="lcp-qnote">${tx('Nguồn chỉ có 1 mức')}</div>`;
      qMenu.hidden = !qMenu.hidden;
      menuOpen = !qMenu.hidden; // menu đang mở ⇒ thanh điều khiển không tự ẩn
    };
    qMenu.onclick = (e) => {
      if (e.target.closest('[data-q-only]')) { qMenu.hidden = true; menuOpen = false; return; }
      const b = e.target.closest('[data-q]');
      if (!b) return;
      e.stopPropagation();
      ls.set('lc-q', b.dataset.q);
      if (hls) hls.currentLevel = qIndex(); // -1 = tự động
      qMenu.hidden = true;
      menuOpen = false;
      wake();
    };
    const closeQ = (e) => { if (!e.target.closest('.lcp-q-wrap') && !qMenu.hidden) { qMenu.hidden = true; menuOpen = false; } };
    document.addEventListener('click', closeQ);
    if (video.readyState >= 1) showRes();

    // Nút tua ±5 giây (phím J / L, chạm 2 lần vẫn ±10s)
    $('.lcp-back10').onclick = () => seek(video.currentTime - 5);
    $('.lcp-fwd10').onclick = () => seek(video.currentTime + 5);
    if (o.onPrev) $('.lcp-prev').onclick = o.onPrev;
    if (o.onNext) $('.lcp-nextbtn').onclick = o.onNext;

    // ---- Phím tắt (kiểu YouTube) ----
    function onKey(e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const tg = e.target;
      if (tg.matches && tg.matches('input:not([type=range]), textarea, select, [contenteditable]')) return;
      const d = dur();
      let handled = true;
      switch (e.key) {
        case ' ': case 'k': case 'K': togglePlay(); osd(svg(video.paused ? 'pause' : 'play')); break;
        case 'ArrowLeft': seek(video.currentTime - 5); break;
        case 'ArrowRight': seek(video.currentTime + 5); break;
        case 'j': case 'J': seek(video.currentTime - 10); break;
        case 'l': case 'L': seek(video.currentTime + 10); break;
        case 'ArrowUp': changeVol(0.05); break;
        case 'ArrowDown': changeVol(-0.05); break;
        case 'm': case 'M': video.muted = !video.muted; osd(svg(video.muted ? 'mute' : 'vol')); break;
        case 'f': case 'F': toggleFs(); break;
        case 't': case 'T': toggleTheater(); break;
        case 'i': case 'I': togglePip(); break;
        case 'Home': seek(0); break;
        case 'End': seek(d); break;
        case '<': setRate(SPEEDS[Math.max(0, SPEEDS.indexOf(video.playbackRate) - 1)] ?? 1); break;
        case '>': setRate(SPEEDS[Math.min(SPEEDS.length - 1, SPEEDS.indexOf(video.playbackRate) + 1)] ?? 1); break;
        case ',': if (video.paused) seek(video.currentTime - 1 / 30, false); break;
        case '.': if (video.paused) seek(video.currentTime + 1 / 30, false); break;
        case '?': el.help.hidden = !el.help.hidden; break;
        case 'Escape': if (!el.help.hidden) el.help.hidden = true; else if (!el.next.hidden) stopNext(); else handled = false; break;
        default:
          if (e.shiftKey && (e.key === 'N' || e.key === 'n') && o.onNext) o.onNext();
          else if (e.shiftKey && (e.key === 'P' || e.key === 'p') && o.onPrev) o.onPrev();
          else if (/^[0-9]$/.test(e.key) && d) seek(d * +e.key / 10);
          else handled = false;
      }
      if (handled) { e.preventDefault(); wake(); }
    }
    document.addEventListener('keydown', onKey);
    el.help.onclick = () => { el.help.hidden = true; };

    // ---- Media Session (phím media trên bàn phím / tai nghe / màn hình khoá) ----
    if ('mediaSession' in navigator) {
      try {
        navigator.mediaSession.metadata = new MediaMetadata({ title: o.title || '', artist: 'Kho Truyện', artwork: o.poster ? [{ src: o.poster, sizes: '480x270', type: 'image/jpeg' }] : [] });
        const ms = navigator.mediaSession;
        ms.setActionHandler('play', () => video.play());
        ms.setActionHandler('pause', () => video.pause());
        ms.setActionHandler('seekbackward', () => seek(video.currentTime - 10));
        ms.setActionHandler('seekforward', () => seek(video.currentTime + 10));
        ms.setActionHandler('previoustrack', o.onPrev || null);
        ms.setActionHandler('nexttrack', o.onNext || null);
      } catch { }
    }

    syncPlay(); syncTime(); syncBodyFs();
    load(o.src, o.kind, 0);

    return {
      video, o, // o.src / o.kind: link đang phát (đổi khi lấy link mới) — media.js đọc trước phụ đề mở cùng link
      pngStripLoader, oneCodec,
      destroy() {
        document.removeEventListener('keydown', onKey);
        document.removeEventListener('click', closeMenu);
        document.removeEventListener('click', closeQ);
        document.removeEventListener('fullscreenchange', syncFs);
        document.removeEventListener('webkitfullscreenchange', syncFs);
        for (const id of timers) clearTimeout(id);
        timers.clear();
        stopNext();
        // Dừng tải video ngay (giải phóng kết nối tới proxy)
        if (hls) { hls.destroy(); hls = null; }
        video.pause(); video.removeAttribute('src'); video.load();
        // Rời trang xem (không còn player nào) mà đang toàn màn hình → thoát, tránh kẹt trang danh sách ở fullscreen
        setTimeout(() => { if (!document.querySelector('.lcp')) exitFs(); }, 0);
      },
    };
  }

  window.LCPlayer = { mount };
})();
