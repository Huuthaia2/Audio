# -*- coding: utf-8 -*-
"""
Dịch ảnh truyện tranh bằng Google Lens (2026-12-08) — thay Tesseract.js trong trình duyệt (imt.js).

Local Cinema dịch bằng Google Dịch hình ảnh trong cửa sổ Chromium ẩn (Electron) — điện thoại (Termux) không chạy được.
Google Lens dùng chung bộ nhận chữ + dịch với Google Dịch hình ảnh nhưng gọi được bằng Python thuần (thư viện
chrome-lens-py): tự nhận ngôn ngữ, trả chữ + vị trí từng bong bóng + bản dịch, tự vẽ đè chữ Việt lên ảnh (manga_mode).
Endpoint không chính thức ⇒ Google đổi là hỏng: web tự quay về Tesseract khi /media/lens lỗi.

    GET /media/lens/ok          ⇒ {ok: true/false, err}  (web hỏi 1 lần: server có Lens không)
    GET /media/lens?p=<đường>   ⇒ ảnh đã dịch (image/webp) | 204 không có chữ | 502 lỗi
        <đường> = đường dẫn ảnh trên CHÍNH server này (/m?s=..&u=.. hoặc /media/web/img/<id>/<i>), server tự tải qua
        cổng nội bộ ⇒ trình duyệt không phải gửi ảnh lên (điện thoại làm server, mạng tải lên chậm).

Cài trên Termux: pkg install python-pillow ; pip install chrome-lens-py
"""
import asyncio
import io
import math
import os
import re
import threading
import time
from collections import OrderedDict

import requests

LOCAL = 'http://127.0.0.1:9999'   # cổng StoryHandler (không cần mã khoá)
TARGET = 'vi'
SEG_RATIO = 2.0                   # ảnh dài (webtoon) ⇒ cắt đoạn cao ≤ 2 × rộng, Lens thu ảnh về ~1600px là mất chữ
CACHE_MAX = 80                    # giữ 80 ảnh đã dịch trong RAM (trình đọc dịch trước tới 40 trang)
TILT_MAX = 45                     # chữ xoay ≥ 45° (in dọc nghiêng đầu) ⇒ viết thẳng; nghiêng nhẹ vẫn đọc được và
                                  # thư viện xoá chữ nghiêng không hết ⇒ dựng thẳng lại lộ chữ gốc
_CJK = re.compile(r'[぀-ヿ㐀-鿿豈-﫿＀-￯]')

try:
    from chrome_lens_py import LensAPI
    from chrome_lens_py.core import text_renderer as _tr
    from PIL import Image, ImageStat
    _err = ''
except Exception as e:            # chưa cài thư viện ⇒ web dùng Tesseract như cũ
    LensAPI = None
    _err = f'chưa cài chrome-lens-py ({e})'

_loop = None
_api = None
_lock = threading.Lock()
_clock = threading.Lock()       # _cache dùng chung giữa các luồng của ThreadedHTTPServer
_cache = OrderedDict()            # đường ảnh ⇒ bytes webp | b'' (không có chữ)


def _font():
    # Font có dấu tiếng Việt: Android có Roboto, Windows có Arial
    for p in ('/system/fonts/Roboto-Regular.ttf', 'C:/Windows/Fonts/arial.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if os.path.exists(p):
            return p
    return None


def _start():
    global _loop, _api
    with _lock:
        if _loop:
            return
        _loop = asyncio.new_event_loop()
        threading.Thread(target=_loop.run_forever, daemon=True).start()

        async def mk():
            return LensAPI(font_path=_font(), max_concurrent=3)  # trình đọc gửi 3 trang song song (imt.js IMT_PAR)
        _api = asyncio.run_coroutine_threadsafe(mk(), _loop).result(30)


def _cuts(im):
    """Chỗ cắt ảnh dài: tìm hàng ngang trơn (ít chênh màu) để không cắt ngang bong bóng."""
    W, H = im.size
    seg = int(W * SEG_RATIO)
    if H <= seg * 1.25:
        return [0, H]
    g = im.convert('L')
    cuts, y = [0], 0
    while H - y > seg * 1.25:
        best, best_s = y + seg, 1e9
        for yy in range(y + seg, y + seg // 2, -3):
            s = ImageStat.Stat(g.crop((0, yy, W, yy + 1))).stddev[0]
            if s < 2:
                best = yy
                break
            if s < best_s:
                best, best_s = yy, s
        cuts.append(best)
        y = best
    cuts.append(H)
    return cuts


def _gtrans(text):
    """Dịch lại câu đã nối từ các cột (Google Dịch chữ, cùng endpoint mTtGoogle của media.js)."""
    r = requests.get('https://translate.googleapis.com/translate_a/single', timeout=10,
                     params={'client': 'gtx', 'sl': 'auto', 'tl': TARGET, 'dt': 't', 'q': text})
    r.raise_for_status()
    return ''.join(s[0] for s in r.json()[0] if s and s[0]).strip()


def _upright_groups(resp, W, H):
    """Như userscript _dịch (2026-12-09): Lens tách MỖI CỘT chữ dọc thành 1 đoạn, dịch rời từng cột ⇒ bong bóng
    nhiều cột ra mấy dải chữ Việt hẹp, sai thứ tự đọc; đoạn chữ in xoay (-90°...) thì chữ Việt vẽ xoay theo ⇒ ngẹo cổ.
    Lấy các đoạn đó ra (tắt trong resp để thư viện không vẽ), gom cột sát nhau thành 1 bong bóng."""
    paras, gleams, items = resp.text.text_layout.paragraphs, resp.deep_gleams, []
    for i, p in enumerate(paras):
        if i >= len(gleams) or not gleams[i].HasField('translation') or not p.HasField('geometry'):
            continue
        d = gleams[i].translation
        if d.status.code != _tr._TRANSLATION_STATUS_SUCCESS or not d.translation.strip():
            continue
        b = p.geometry.bounding_box
        tilt = abs(math.degrees(b.rotation_z)) % 180
        tilt = min(tilt, 180 - tilt)
        vert = d.writing_direction == _tr._WRITING_DIRECTION_TOP_TO_BOTTOM
        if not vert and tilt <= TILT_MAX:
            continue
        xs, ys = zip(*_tr._box_corners(b, W, H))
        lb = [ln.geometry.bounding_box for ln in p.lines]
        items.append({'p': p, 'd': d, 'vert': vert, 'x0': min(xs), 'x1': max(xs), 'y0': min(ys), 'y1': max(ys),
                      # cỡ chữ gốc ≈ bề hẹp của dòng / cột
                      'ch': min((min(x.width * W, x.height * H) for x in lb), default=min(b.width * W, b.height * H)),
                      'src': ''.join(w.plain_text + w.text_separator for ln in p.lines for w in ln.words).strip(),
                      'vi': d.translation.strip()})
    for it in items:
        it['d'].status.code = 0
    # cột dọc cạnh nhau (cách ≤ 0.8 bề rộng cột) + chồng nhau theo chiều dọc ⇒ cùng bong bóng
    root = list(range(len(items)))

    def find(k):
        while root[k] != k:
            root[k] = root[root[k]]
            k = root[k]
        return k
    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            if not (a['vert'] and b['vert']):
                continue
            gap = max(a['x0'], b['x0']) - min(a['x1'], b['x1'])
            ov = min(a['y1'], b['y1']) - max(a['y0'], b['y0'])
            if gap <= 0.8 * max(a['ch'], b['ch']) and ov > 0.3 * min(a['y1'] - a['y0'], b['y1'] - b['y0']):
                root[find(i)] = find(j)
    groups = {}
    for k, it in enumerate(items):
        groups.setdefault(find(k), []).append(it)
    # chữ dọc đọc từ phải sang trái
    return [sorted(g, key=lambda it: -(it['x0'] + it['x1'])) for g in groups.values()]


def _draw_upright(canvas, g):
    """Xoá chữ gốc của nhóm rồi viết bản dịch NGANG, không xoay, trong ô nới rộng (giữ tâm)."""
    W, H = canvas.size
    if len(g) > 1:
        src = ''
        for it in g:  # nối cột: chữ Á liền nhau không cách
            src += ('' if not src or (_CJK.search(src[-1]) and _CJK.search(it['src'][:1])) else ' ') + it['src']
        try:
            text = _gtrans(src)
        except Exception as e:
            print(f'[Lens] dịch lại chữ dọc lỗi: {e}')
            text = ''
        text = text or ' '.join(it['vi'] for it in g)
    else:
        text = g[0]['vi']
    for it in g:
        _tr._erase_text_area(canvas, it['p'], it['d'], 0.45)
    x0, x1 = min(it['x0'] for it in g), max(it['x1'] for it in g)
    y0, y1 = min(it['y0'] for it in g), max(it['y1'] for it in g)
    w, h = x1 - x0, y1 - y0
    # cột hẹp cao ⇒ nới ngang cho chữ ngang đủ chỗ; giới hạn theo diện tích cột kẻo tràn khỏi bong bóng 1 cột cao
    nw = min(W, max(w * 1.45, min(h * 0.8, 1.6 * math.sqrt(w * h))))
    cx = max(nw / 2, min(W - nw / 2, (x0 + x1) / 2))
    plan = _tr.FontPlan.resolve(text, _font())
    font, size, lines = _tr.fit_text_block(text, plan, nw, h)
    # không to hơn chữ gốc bao nhiêu (ô nới rộng ⇒ dễ ra chữ khổng lồ), không nhỏ hơn 14px như manga_mode
    cap = max(14, round(1.15 * max(it['ch'] for it in g)))
    if size > cap or size < 14:
        size = cap if size > cap else 14
        font = plan.at(size)
        lines = _tr._wrap_text(text, font, nw)
    st = g[0]['d'].line[0].style if g[0]['d'].line else None
    color = _tr._argb_to_rgba(st.text_color) if st else (0, 0, 0, 255)
    outline = _tr._argb_to_rgba(st.background_primary_color) if st else None
    tile = _tr._render_text_block(lines, font, nw, h, color, _tr.outline_px(size) if outline else 0, outline,
                                  'center', grow=True)
    _tr._paste_rotated(canvas, tile, cx, (y0 + y1) / 2, 0)


def _lens_part(part):
    """1 đoạn ảnh (RGB) ⇒ ảnh đã vẽ chữ Việt, None nếu không có chữ."""
    buf = io.BytesIO()
    part.save(buf, 'JPEG', quality=92)
    r = asyncio.run_coroutine_threadsafe(_api.process_image(
        buf.getvalue(), target_translation_language=TARGET, include_raw_response=True), _loop).result(120)
    resp = r.get('raw_response_objects')
    if not r.get('translated_text') or resp is None:
        return None
    groups = _upright_groups(resp, *part.size)
    canvas = _tr.render_translation_overlay(part, resp, font_path=_font(), manga_mode=True)
    for g in groups:
        _draw_upright(canvas, g)
    return canvas.convert('RGB')


def _lens(img_bytes):
    """Ảnh gốc (bytes) ⇒ bytes webp đã dịch, b'' nếu không có chữ."""
    im = Image.open(io.BytesIO(img_bytes))
    if getattr(im, 'n_frames', 1) > 1:     # ảnh động: dịch là mất chuyển động ⇒ để nguyên
        return b''
    im.load()
    im = im.convert('RGB')
    cuts = _cuts(im)
    out, changed = im.copy(), False
    for y0, y1 in zip(cuts, cuts[1:]):
        res = _lens_part(im.crop((0, y0, im.width, y1)))
        if res is not None:
            out.paste(res, (0, y0))
            changed = True
    if not changed:
        return b''
    buf = io.BytesIO()
    out.save(buf, 'WEBP', quality=85, method=0)  # method mặc định (4) nén chậm gấp ~5 (PC 216ms / trang ⇒ điện thoại 1-2s)
    return buf.getvalue()


def translate_path(p):
    with _clock:
        if p in _cache:
            _cache.move_to_end(p)
            return _cache[p]
    _start()
    r = requests.get(LOCAL + p, timeout=(10, 90))
    if not r.ok or not (r.headers.get('Content-Type') or '').startswith('image/'):
        raise RuntimeError(f'tải ảnh lỗi HTTP {r.status_code}')
    t0 = time.time()
    res = _lens(r.content)
    print(f'[Lens] dịch ảnh {len(r.content) // 1024} KB trong {time.time() - t0:.1f}s' + ('' if res else ' (không có chữ)'))
    with _clock:
        _cache[p] = res
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return res


def handle(h, path, qs):
    """Trả True nếu là request /media/lens (đã trả lời)."""
    import media_proxy
    if path == '/media/lens/ok':
        media_proxy._json(h, {'ok': LensAPI is not None, 'err': _err})
        return True
    if path != '/media/lens':
        return False
    p = qs.get('p', [''])[0]
    # chỉ cho tải ảnh từ các route ảnh của chính server (không thành proxy mở / không gọi vòng lại chính nó)
    if not (p.startswith('/m?') or p.startswith('/media/web/img/')):
        media_proxy._send(h, 400, 'p phải là đường ảnh của server'.encode('utf-8'), 'text/plain; charset=utf-8')
        return True
    if LensAPI is None:
        media_proxy._send(h, 503, _err.encode('utf-8'), 'text/plain; charset=utf-8')
        return True
    try:
        res = translate_path(p)
    except Exception as e:
        print(f'[Lens] lỗi: {e}')
        media_proxy._send(h, 502, f'Lens lỗi: {e}'.encode('utf-8'), 'text/plain; charset=utf-8')
        return True
    if not res:
        media_proxy._send(h, 204, b'', 'text/plain')
    else:
        media_proxy._send(h, 200, res, 'image/webp', {'Cache-Control': 'max-age=604800'})
    return True
