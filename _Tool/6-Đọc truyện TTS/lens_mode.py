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
import os
import threading
import time
from collections import OrderedDict

import requests

LOCAL = 'http://127.0.0.1:9999'   # cổng StoryHandler (không cần mã khoá)
TARGET = 'vi'
SEG_RATIO = 2.0                   # ảnh dài (webtoon) ⇒ cắt đoạn cao ≤ 2 × rộng, Lens thu ảnh về ~1600px là mất chữ
CACHE_MAX = 80                    # giữ 80 ảnh đã dịch trong RAM (trình đọc dịch trước tới 40 trang)

try:
    from chrome_lens_py import LensAPI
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
        part = im.crop((0, y0, im.width, y1))
        buf = io.BytesIO()
        part.save(buf, 'JPEG', quality=92)
        r = asyncio.run_coroutine_threadsafe(_api.process_image(
            buf.getvalue(), target_translation_language=TARGET, manga_mode=True,
            return_overlay=True, overlay_format='png', output_format='blocks'), _loop).result(120)
        if r.get('overlay_image'):
            out.paste(Image.open(io.BytesIO(r['overlay_image'])).convert('RGB'), (0, y0))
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
