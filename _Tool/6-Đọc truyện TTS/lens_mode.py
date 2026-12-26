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
import hashlib
import io
import json
import math
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import requests

LOCAL = 'http://127.0.0.1:9999'   # cổng StoryHandler (không cần mã khoá)
TARGET = 'vi'
SEG_RATIO = 2.0                   # ảnh dài (webtoon) ⇒ cắt đoạn cao ≤ 2 × rộng, Lens thu ảnh về ~1600px là mất chữ
CACHE_MAX = 80                    # giữ 80 ảnh đã dịch trong RAM (trình đọc dịch trước tới 40 trang)
# Ảnh đã dịch lưu ĐĨA (2026-12-26): mở lại truyện / bật lại server là có ngay, khỏi gọi Google lần nữa
DISK_DIR = os.environ.get('KHO_LENS_DIR') or os.path.join(os.path.expanduser('~'), '.kho_lens')
DISK_MAX = 300 * 1024 * 1024      # quá ⇒ xoá ảnh lâu không xem nhất tới còn 80%
DISK_VER = 1                      # đổi cách dịch / vẽ ⇒ tăng số này để bỏ ảnh cũ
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
# Mọi việc VẼ chữ chạy ở 1 luồng cố định (2026-12-26, đo trên A10): thư viện nhớ phông chữ theo TỪNG LUỒNG, server lại mở
# luồng mới mỗi request ⇒ trang nào cũng nạp lại phông ở mọi cỡ; 3 trang vẽ cùng lúc còn giành CPU, chậm hơn làm lần lượt
_paint = ThreadPoolExecutor(1)
_plocks = {}                      # đường ảnh ⇒ [khoá, số luồng đang chờ]: 2 request cùng ảnh ⇒ dịch 1 lần
_disk_writes = 0
_cache = OrderedDict()            # đường ảnh ⇒ (bytes webp | b'' (không có chữ), các câu đã dịch)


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
            return LensAPI(font_path=_font(), max_concurrent=5)  # 3 trang song song (imt.js IMT_PAR) + các đoạn của ảnh dài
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


def _gtrans_many(texts):
    """Dịch mọi bong bóng chữ dọc của trang trong 1 LẦN gọi (2026-12-26): trước gọi gtx lần lượt từng bong bóng, chiếm ~80%
    thời gian 1 trang và hay bị chặn 429. Cổng web (gweb) ⇒ thử lại 1 lần ⇒ gtx song song. Câu hỏng ⇒ ''."""
    if not texts:
        return []
    import gweb
    for _ in range(2):
        try:
            return gweb._web(texts, 'auto', TARGET)
        except Exception as e:
            err = e
    print(f'[Lens] cổng web lỗi ({err}) ⇒ dùng gtx')

    def one(t):
        try:
            return _gtrans(t)
        except Exception as e:
            print(f'[Lens] dịch lại chữ dọc lỗi: {e}')
            return ''
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(one, texts))


def _group_src(g):
    src = ''
    for it in g:  # nối cột: chữ Á liền nhau không cách
        src += ('' if not src or (_CJK.search(src[-1]) and _CJK.search(it['src'][:1])) else ' ') + it['src']
    return src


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


def _draw_upright(canvas, g, text=''):
    """Xoá chữ gốc của nhóm rồi viết bản dịch NGANG, không xoay, trong ô nới rộng (giữ tâm)."""
    W, H = canvas.size
    text = text or ' '.join(it['vi'] for it in g)   # text: bản dịch câu đã nối các cột (_gtrans_many)
    for it in g:
        _tr._erase_text_area(canvas, it['p'], it['d'], 0.45)
    x0, x1 = min(it['x0'] for it in g), max(it['x1'] for it in g)
    y0, y1 = min(it['y0'] for it in g), max(it['y1'] for it in g)
    w, h = x1 - x0, y1 - y0
    # cột hẹp cao ⇒ nới ngang cho chữ ngang đủ chỗ; giới hạn theo diện tích cột kẻo tràn khỏi bong bóng 1 cột cao
    nw = min(W, max(w * 1.45, min(h * 0.8, 1.6 * math.sqrt(w * h))))
    cx = max(nw / 2, min(W - nw / 2, (x0 + x1) / 2))
    plan = _tr.FontPlan.resolve(text, _font())
    # không to hơn chữ gốc bao nhiêu (ô nới rộng ⇒ dễ ra chữ khổng lồ), không nhỏ hơn 14px như manga_mode
    cap = max(14, round(1.15 * max(it['ch'] for it in g)))
    font, size, lines = _tr.fit_text_block(text, plan, nw, h)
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
    return text


def _lens_part(part):
    """1 đoạn ảnh (RGB) ⇒ (ảnh đã vẽ chữ Việt, các câu [{x0, y0, x1, y1 (px trong đoạn), t}], dịch đủ?), None nếu không có chữ.
    Các câu cho nút Đọc của trình xem ảnh (anh Thai 2026-12-22): web xếp trái ⇒ phải, trên ⇒ dưới rồi đọc giọng Google."""
    r = asyncio.run_coroutine_threadsafe(_api.process_image(
        part, target_translation_language=TARGET, include_raw_response=True), _loop).result(120)
    resp = r.get('raw_response_objects')
    if not r.get('translated_text') or resp is None:
        return None
    W, H = part.size
    groups = _upright_groups(resp, W, H)
    texts = _flat_texts(resp, W, H)   # đọc TRƯỚC khi vẽ (đoạn chữ dọc đã bị tắt trong _upright_groups ⇒ chỉ còn chữ ngang)
    multi = [g for g in groups if len(g) > 1]
    vi = _gtrans_many([_group_src(g) for g in multi])
    tr = {id(g): t for g, t in zip(multi, vi)}
    im = _paint.submit(_paint_part, part, resp, groups, tr, texts).result()
    return im, [x for x in texts if x['t'].strip()], all(vi)


def _paint_part(part, resp, groups, tr, texts):
    """Vẽ chữ Việt lên đoạn ảnh (chạy trong luồng _paint), thêm câu của các nhóm chữ dọc vào texts."""
    canvas = _tr.render_translation_overlay(part, resp, font_path=_font(), manga_mode=True)
    for g in groups:
        t = _draw_upright(canvas, g, tr.get(id(g), ''))
        texts.append({'x0': min(it['x0'] for it in g), 'y0': min(it['y0'] for it in g),
                      'x1': max(it['x1'] for it in g), 'y1': max(it['y1'] for it in g), 't': t,
                      's': ' '.join(it['src'] for it in g)})
    return canvas.convert('RGB')


def _flat_texts(resp, W, H):
    """Đoạn chữ ngang Lens dịch được (thư viện tự vẽ) ⇒ [{x0, y0, x1, y1, t}] theo px của đoạn ảnh."""
    out = []
    paras, gleams = resp.text.text_layout.paragraphs, resp.deep_gleams
    for i, p in enumerate(paras):
        if i >= len(gleams) or not gleams[i].HasField('translation') or not p.HasField('geometry'):
            continue
        d = gleams[i].translation
        if d.status.code != _tr._TRANSLATION_STATUS_SUCCESS or not d.translation.strip():
            continue
        xs, ys = zip(*_tr._box_corners(p.geometry.bounding_box, W, H))
        out.append({'x0': min(xs), 'y0': min(ys), 'x1': max(xs), 'y1': max(ys), 't': d.translation.strip(),
                    's': ''.join(w.plain_text + w.text_separator for ln in p.lines for w in ln.words).strip()})
    return out


def _lens(img_bytes):
    """Ảnh gốc (bytes) ⇒ (bytes webp đã dịch, các câu {x0, y0, x1, y1 (tỉ lệ 0–1 của cả ảnh), t}, dịch đủ?); b'' nếu không có chữ."""
    im = Image.open(io.BytesIO(img_bytes))
    if getattr(im, 'n_frames', 1) > 1:     # ảnh động: dịch là mất chuyển động ⇒ để nguyên
        return b'', [], True
    im.load()
    im = im.convert('RGB')
    cuts = _cuts(im)
    out, changed, texts, full = im.copy(), False, [], True
    W, H = im.size
    parts = [im.crop((0, y0, W, y1)) for y0, y1 in zip(cuts, cuts[1:])]
    if len(parts) > 1:   # ảnh dài (webtoon): các đoạn dịch song song
        with ThreadPoolExecutor(min(3, len(parts))) as ex:
            done = list(ex.map(_lens_part, parts))
    else:
        done = [_lens_part(parts[0])]
    for y0, res in zip(cuts, done):
        if res is not None:
            full = full and res[2]
            out.paste(res[0], (0, y0))
            changed = True
            for x in res[1]:
                texts.append({'x0': round(x['x0'] / W, 4), 'x1': round(x['x1'] / W, 4),
                              'y0': round((x['y0'] + y0) / H, 4), 'y1': round((x['y1'] + y0) / H, 4), 't': x['t'],
                              's': x.get('s', '')})  # s: chữ gốc ⇒ web nhận ra logo / chữ ghi công để khỏi đọc
    if not changed:
        return b'', [], True
    buf = io.BytesIO()
    out.save(buf, 'WEBP', quality=85, method=0)  # method mặc định (4) nén chậm gấp ~5 (PC 216ms / trang ⇒ điện thoại 1-2s)
    return buf.getvalue(), texts, full


def _disk_file(p):
    k = hashlib.sha1(f'{DISK_VER}|{p}'.encode('utf-8')).hexdigest()
    return os.path.join(DISK_DIR, k[:2], k)


def _disk_get(p):
    """File = 1 dòng JSON các câu + ảnh webp."""
    f = _disk_file(p)
    try:
        with open(f, 'rb') as fh:
            texts, img = json.loads(fh.readline()), fh.read()
        os.utime(f)   # vừa xem (dọn theo mtime)
        return (img, texts) if img else None
    except (OSError, ValueError):
        return None


def _disk_put(p, img, texts):
    global _disk_writes
    f = _disk_file(p)
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f + '.tmp', 'wb') as fh:
            fh.write(json.dumps(texts, ensure_ascii=False).encode('utf-8') + b'\n' + img)
        os.replace(f + '.tmp', f)
    except OSError as e:
        print(f'[Lens] lưu ảnh dịch lỗi: {e}')
        return
    _disk_writes += 1
    if _disk_writes % 100 == 0:
        threading.Thread(target=_disk_prune, daemon=True).start()


def _disk_prune():
    try:
        fs = []
        for d, _, ns in os.walk(DISK_DIR):
            for n in ns:
                st = os.stat(os.path.join(d, n))
                fs.append((st.st_mtime, st.st_size, os.path.join(d, n)))
        total = sum(s for _, s, _ in fs)
        if total <= DISK_MAX:
            return
        for _, s, f in sorted(fs):
            os.remove(f)
            total -= s
            if total <= DISK_MAX * 0.8:
                break
    except OSError as e:
        print(f'[Lens] dọn ảnh dịch lỗi: {e}')


def _remember(p, res):
    with _clock:
        _cache[p] = res
        _cache.move_to_end(p)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return res


def translate_path(p):
    # Cuộn qua rồi cuộn lại ⇒ web huỷ request cũ và gửi lại, server vẫn đang dịch bản đầu ⇒ chờ bản đó, không dịch 2 lần
    with _clock:
        lk = _plocks.setdefault(p, [threading.Lock(), 0])
        lk[1] += 1
    try:
        with lk[0]:
            return _translate_path(p)
    finally:
        with _clock:
            lk[1] -= 1
            if not lk[1]:
                _plocks.pop(p, None)


def _translate_path(p):
    with _clock:
        if p in _cache:
            _cache.move_to_end(p)
            return _cache[p]
    res = _disk_get(p)
    if res:
        return _remember(p, res)
    _start()
    r = requests.get(LOCAL + p, timeout=(10, 90))
    if not r.ok or not (r.headers.get('Content-Type') or '').startswith('image/'):
        raise RuntimeError(f'tải ảnh lỗi HTTP {r.status_code}')
    t0 = time.time()
    *res, full = _lens(r.content)
    res = tuple(res)
    print(f'[Lens] dịch ảnh {len(r.content) // 1024} KB trong {time.time() - t0:.1f}s' + ('' if res[0] else ' (không có chữ)'))
    if res[0] and full:   # "không có chữ" / dịch thiếu có thể do Google lỗi lúc đó ⇒ chỉ nhớ RAM, lần sau dịch lại
        _disk_put(p, *res)
    return _remember(p, res)


# ---------------------------------------------------------------- phụ đề trực tiếp (2026-12-12)
# Phim chưa có Media/sub/<id>.vtt (video_sub.py làm sẵn trên PC) ⇒ web chụp dải đáy khung hình mỗi lúc chữ đổi, POST
# ảnh JPEG lên /media/lens/sub ⇒ Lens đọc chữ (~0,3s/ảnh sau lần đầu) ⇒ dòng tiếng Trung dịch bằng Google Dịch chữ
# (nhớ RAM theo câu: phim lặp câu, tua lại khỏi dịch lại) ⇒ {zh, en, vi, y}. y = mép trên dòng Trung, tỉ lệ cao ảnh gửi lên.
_WM_ZH = re.compile(r'[黄黃果短剧劇]{2,}')
_WM_EN = re.compile(r'\S*(?:huang|guoai|hgai|gai\d)\S*|\b[\w-]+\.(?:com?|net|cc|tv)\b|^(?:AI|ai)\b|\bAI$', re.I)
_HAN = re.compile(r'[㐀-鿿]')
_tcache = OrderedDict()
_static = OrderedDict()  # id video ⇒ sub_wm.Static (chữ đứng yên cả phim = logo), giữ 20 phim gần nhất


def _gt_cached(text, sl):
    with _clock:
        if text in _tcache:
            _tcache.move_to_end(text)
            return _tcache[text]
    import gweb  # cổng web của Google Dịch (khó bị chặn hơn gtx), hỏng tự về gtx
    out = gweb.translate([text], sl)[0]
    with _clock:
        _tcache[text] = out
        while len(_tcache) > 3000:
            _tcache.popitem(last=False)
    return out


def sub_text(data, vid=''):
    _start()
    r = asyncio.run_coroutine_threadsafe(_api.process_image(data, output_format='lines', target_translation_language=TARGET),
                                         _loop).result(30)
    import sub_wm
    lines = []  # gom chữ theo dòng (tâm dọc gần nhau), chỉ lấy chữ nằm khúc giữa (phụ đề căn giữa)
    for w in r.get('word_data') or []:
        g = w.get('geometry')
        if not g:
            continue
        cy, hh, cx = g.get('center_y', 0), g.get('height', 0), g.get('center_x', .5)
        if abs(cx - .5) > .42:
            continue
        for ln in lines:
            if abs(ln['cy'] - cy) < max(ln['h'], hh) * .5:
                ln['w'].append(w)
                break
        else:
            lines.append({'cy': cy, 'h': hh, 'w': [w]})
    # Mỗi dòng tách thành cụm theo khoảng trống ngang (logo góc nằm cùng hàng với phụ đề ⇒ cụm riêng) ⇒ bỏ cụm là logo
    # + cụm ngắn sát logo (sub_wm, 2026-12-18: trước chỉ xoá mẩu khớp regex ⇒ mảnh logo đọc lệch vẫn lọt vào câu)
    chunks = []
    for ln in lines:
        ws = sorted(ln['w'], key=lambda w: w['geometry']['center_x'])
        cur = None
        for w in ws:
            g = w['geometry']
            x0, x1 = g['center_x'] - g.get('width', 0) / 2, g['center_x'] + g.get('width', 0) / 2
            if cur and x0 - cur['x1'] > max(ln['h'], g.get('height', 0)) * 1.5:
                chunks.append(cur)
                cur = None
            if cur is None:
                cur = {'ws': [], 'x0': x0, 'x1': x1, 'y0': ln['cy'] - ln['h'] / 2, 'y1': ln['cy'] + ln['h'] / 2, 'cy': ln['cy'], 'h': ln['h']}
            cur['ws'].append(w)
            cur['x1'] = max(cur['x1'], x1)
        if cur:
            chunks.append(cur)
    for c in chunks:
        c['t'] = ''.join(w['word'] + (w.get('separator') or '') for w in c['ws']).strip()
    # chữ mờ / tối (logo chìm) + chữ đứng yên suốt phim (nhớ theo video) ⇒ cũng là logo
    extra = set()
    try:
        gray = Image.open(io.BytesIO(data)).convert('L')
        W, H = gray.size
        for i, c in enumerate(chunks):
            box = (max(0, int(c['x0'] * W)), max(0, int(c['y0'] * H)), min(W, int(c['x1'] * W) + 1), min(H, int(c['y1'] * H) + 1))
            if box[2] > box[0] and box[3] > box[1] and sub_wm.faint_hist(gray.crop(box).histogram()):
                extra.add(i)
    except Exception as e:
        print(f'[Lens sub] đo độ sáng lỗi: {e}')
    if vid:
        with _clock:
            st = _static.pop(vid, None) or sub_wm.Static()
            _static[vid] = st
            while len(_static) > 20:
                _static.popitem(last=False)
            extra |= st.check([c['t'] for c in chunks], time.time())  # trong khoá: web gửi 2 ảnh song song
    bad = sub_wm.drop(chunks, extra)
    had_wm = bool(bad)
    lines = {}
    for i, c in enumerate(chunks):
        if i not in bad:
            ln = lines.setdefault(round(c['cy'], 3), {'cy': c['cy'], 'h': c['h'], 'ts': []})
            ln['ts'].append((c['x0'], c['t']))
    zh, en, y = [], [], None
    for ln in sorted(lines.values(), key=lambda l: l['cy']):
        t = ' '.join(s for _, s in sorted(ln['ts']))
        t0 = t
        t = sub_wm.strip_bits(t)
        had_wm = had_wm or t != t0.strip()
        if not t:
            continue
        if _HAN.search(t):
            zh.append(t.replace(' ', ''))
            y = ln['cy'] - ln['h'] / 2 if y is None else y
        elif re.search(r'[A-Za-z]{2}', t):
            en.append(t)
    zh, en = ''.join(zh), ' '.join(en)
    if not zh and len(re.findall(r'[A-Za-z]', en)) < 4:
        return {'zh': zh, 'en': en, 'vi': '', 'y': y}
    # Bản dịch: nhớ RAM theo câu ⇒ Lens tự dịch (cùng lần gọi, khỏi tốn thêm request) đoạn tiếng Trung (bỏ đoạn logo) ⇒
    # Google Dịch cổng web (dự phòng, gweb.py)
    key = zh or en
    with _clock:
        vi = _tcache.get(key)
    if vi is None:
        src = 'zh' if zh else 'en'
        # khung có logo ⇒ bản dịch Lens (dịch cả đoạn kèm logo ⇒ "(Phim ngắn)", "vở kịch táo") không dùng, dịch câu đã lọc
        tl = [] if had_wm else [d.get('translation', '').strip() for d in r.get('translation_render_data') or []
                                if (d.get('source_language') or '').startswith(src) and d.get('translation')]
        tl = [t for t in tl if not re.search(r'huang|hgai|\.com|Hoàng Quả|Huang Guo|phim ngắn', t, re.I)]
        vi = ' '.join(tl).strip()
        if not vi:
            try:
                vi = _gt_cached(zh, 'zh-CN') if zh else _gt_cached(en, 'en')
            except Exception as e:
                print(f'[Lens sub] Google Dịch lỗi: {e}')
                vi = ''
        if vi:
            with _clock:
                _tcache[key] = vi
    return {'zh': zh, 'en': en, 'vi': vi, 'y': y}


def handle_sub(h):
    import json
    import media_proxy
    if LensAPI is None:
        media_proxy._json(h, {'error': _err}, 503)
        return True
    try:
        n = int(h.headers.get('Content-Length') or 0)
        if not 0 < n <= 2_000_000:
            raise ValueError('ảnh rỗng / quá lớn')
        data = h.rfile.read(n)
        t0 = time.time()
        from urllib.parse import parse_qs, urlparse
        vid = (parse_qs(urlparse(h.path).query).get('v') or [''])[0][:64]
        res = sub_text(data, vid)
        res['ms'] = int((time.time() - t0) * 1000)
    except Exception as e:
        print(f'[Lens sub] lỗi: {e}')
        media_proxy._json(h, {'error': str(e)}, 502)
        return True
    media_proxy._send(h, 200, json.dumps(res, ensure_ascii=False).encode('utf-8'), extra={'Cache-Control': 'no-store'})
    return True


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
    img, texts = res
    if not img:
        media_proxy._send(h, 204, b'', 'text/plain')
    else:
        # các câu (cho nút Đọc) đi kèm trong header: JSON utf-8 ⇒ base64 (header chỉ nhận latin-1)
        import base64
        import json
        tx = base64.b64encode(json.dumps(texts, ensure_ascii=False).encode('utf-8')).decode('ascii')
        media_proxy._send(h, 200, img, 'image/webp', {'Cache-Control': 'max-age=604800', 'X-Lens-Text': tx,
                                                      'Access-Control-Expose-Headers': 'X-Lens-Text'})
    return True
