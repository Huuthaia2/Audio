# -*- coding: utf-8 -*-
"""
Phụ đề tiếng Việt cho video đã có phụ đề cứng (2026-12-12) — chạy trên PC (OCR nặng, điện thoại không chạy nổi).

Video huangguoai… in sẵn 2 dòng phụ đề (tiếng Trung + tiếng Anh) ở đáy khung hình ⇒
    1. ffmpeg đọc thẳng link HLS (không tải cả file), lấy dải đáy khung hình 3 khung/giây
    2. RapidOCR đọc chữ; khung có cùng câu liền nhau ⇒ gộp thành 1 câu (giờ bắt đầu / kết thúc)
    3. Google Dịch cổng web (gweb.py, không cần mã, khó bị chặn) dịch dòng tiếng Trung — thiếu thì dòng tiếng Anh
    4. Ghi Media/sub/<id>.vtt (web phát kèm, chữ Việt nền tối đè lên đúng chỗ phụ đề cũ)
       + Media/sub/<id>.json (chữ Trung / Anh / Việt từng câu — muốn dịch lại bằng AI thì khỏi OCR lại)

Dùng:
    python video_sub.py <id> [<id> ...]        id lấy ở link web: #/video/watch/<id>
    python video_sub.py <id> --retranslate     chỉ dịch lại từ .json đã có
    python video_sub.py <id> --rewrite         chỉ ghi lại .vtt (sau khi sửa tay "vi" trong .json)
    python video_sub.py --rewrite-all          ghi lại .vtt của MỌI phim đã làm

Đổi từ dịch sai (Huo ⇒ Hoắc...): thêm vào "Đổi từ khi đọc" trên web — web đổi chữ phụ đề lúc hiện (media.js mLoadSub),
dùng chung danh sách với truyện, khỏi chạy lại gì.
Cần: ffmpeg trong PATH, pip install rapidocr onnxruntime opencv-python-headless numpy requests
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time

import numpy as np
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import media_proxy as mp  # noqa: E402  (danh mục + adapter nguồn: lấy link mới, header)

SUB_DIR = os.path.join(mp.MEDIA_DIR, 'sub')
FPS = 2                 # khung/giây đem đọc (câu ngắn nhất ~0,7s; 3 khung/giây chậm hơn 1/3 mà giờ câu gần như y vậy)
OUT_W = 1280            # khung gốc thu về rộng này (1080p ⇒ chữ Trung còn ~30px, vẫn đọc tốt)
X_BAND = (0.12, 0.88)   # phụ đề căn giữa ⇒ chỉ đọc khúc giữa bề ngang (ít điểm ảnh ⇒ OCR nhanh, bớt logo góc)
BAND = (0.70, 1.0)      # dải dọc mặc định chứa phụ đề (tỉ lệ chiều cao), tự dò lại bằng _detect_band
CJK = re.compile(r'[㐀-鿿]')
LATIN = re.compile(r'[A-Za-z]')
PUNCT = re.compile(r'[\s\W_]+', re.U)
# Logo chạy chữ của nguồn lướt qua vùng phụ đề (huangguoai: "黄果短剧 AI / huangguoai.com / hgai42.com") ⇒ xoá khỏi câu
WM_ZH = re.compile(r'[黄黃果短剧劇]{2,}')
WM_EN = re.compile(r'\S*(?:huang|guoai|hgai|gai\d)\S*|\b[\w-]+\.(?:com?|net|cc|tv)\b|^(?:AI|ai)\b|\bAI$', re.I)
CJK_END = re.compile(r'^(.*[\u3400-\u9fff\u3000-\u303f\uff00-\uffef])(.*)$')


# ---------------------------------------------------------------- video
def _source(iid):
    kind, it = mp.find_item(iid)
    if not it:
        sys.exit(f'[!] Không thấy video {iid} trong Media/video/*.jsonl')
    url = it['media']
    ad = mp.adapter(it['src'])
    rc = mp.RESOLVED.get(iid)
    m = re.search(r'[?&,](?:e|end|expires?)=(\d{10,13})\b', url)  # pat: key=..,end=<unix>,limit=..
    exp = int(m.group(1)) / (1000 if len(m.group(1)) > 10 else 1) if m else 0
    if rc and time.time() - rc[0] < 600:   # server vừa lấy link mới cho web (dịch trước chạy trong server) ⇒ dùng luôn
        url = rc[1]
    elif it.get('expire') and exp < time.time() + 1200 and ad and hasattr(ad, 'resolve'):
        # hạn ghi trong link còn > 20 phút ⇒ dùng luôn (lấy link mới mất ~5s), như web (media.js expAt)
        r = ad.resolve(it)
        if r and r.get('media'):
            url = r['media']
    hdr = ''.join(f'{k}: {v}\r\n' for k, v in mp.src_headers(it['src'], url).items())
    return it, url, hdr


def _probe(url, hdr):
    o = subprocess.run(['ffprobe', '-v', 'error', '-headers', hdr, '-select_streams', 'v:0',
                        '-show_entries', 'stream=width,height:format=duration', '-of', 'json', url],
                       capture_output=True, text=True, timeout=120)
    j = json.loads(o.stdout or '{}')
    s = (j.get('streams') or [{}])[0]
    if not s.get('width'):
        sys.exit(f'[!] ffprobe không đọc được video: {o.stderr[-300:]}')
    return s['width'], s['height'], float(j.get('format', {}).get('duration') or 0)


def _frames(url, hdr, W, H, band, fps=FPS, ss=None, n=None):
    """Sinh (giây, ảnh BGR của dải phụ đề). Khung thu về rộng OUT_W."""
    y0, y1 = int(H * band[0]) // 2 * 2, int(H * band[1]) // 2 * 2
    x0, x1 = int(W * X_BAND[0]) // 2 * 2, int(W * X_BAND[1]) // 2 * 2
    sc = min(1.0, OUT_W / W)
    ow, oh = int((x1 - x0) * sc) // 2 * 2, int((y1 - y0) * sc) // 2 * 2
    cmd = ['ffmpeg', '-v', 'error', '-headers', hdr]
    if ss is not None:
        cmd += ['-ss', str(ss)]
    cmd += ['-i', url, '-an', '-sn',
            '-vf', f'fps={fps},crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale={ow}:{oh}',
            '-f', 'rawvideo', '-pix_fmt', 'bgr24']
    if n:
        cmd += ['-frames:v', str(n)]
    cmd += ['-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size, i = ow * oh * 3, 0
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield (ss or 0) + i / fps, np.frombuffer(buf, np.uint8).reshape(oh, ow, 3)
            i += 1
    finally:
        p.kill()


# ---------------------------------------------------------------- OCR
_ocr = None


def _engine():
    global _ocr
    if _ocr is None:
        import logging
        from rapidocr import RapidOCR
        _ocr = RapidOCR()
        logging.getLogger('RapidOCR').setLevel(logging.ERROR)
        for hd in logging.getLogger('RapidOCR').handlers:
            hd.setLevel(logging.ERROR)
    return _ocr


def _read(img, st=None, t=0.0):
    """Các dòng chữ nằm giữa khung (phụ đề căn giữa; logo / chữ góc bị bỏ): [(chữ, y_giữa/cao, cao/cao)]."""
    r = _engine()(img)
    if r is None or r.boxes is None:
        return []
    import sub_wm
    h, w = img.shape[:2]
    out = []
    # Khối là logo / mảnh logo sát bên ⇒ bỏ cả khối (sub_wm, 2026-12-18), còn lại xoá mẩu logo dính trong câu như cũ
    boxes = [{'t': t, 'x0': min(p[0] for p in b), 'x1': max(p[0] for p in b), 'y0': min(p[1] for p in b), 'y1': max(p[1] for p in b)}
             for b, t in zip(r.boxes, r.txts)]
    # chữ mờ / tối (logo chìm "COMATOZZE": điểm sáng nhất khối vẫn < sub_wm.FAINT) + chữ đứng yên cả phim (st: sub_wm.Static)
    g = img[:, :, 1] if img.ndim == 3 else img
    extra = set()
    for k, b in enumerate(boxes):
        cut = g[max(0, int(b['y0'])):int(b['y1']) + 1, max(0, int(b['x0'])):int(b['x1']) + 1]
        if cut.size >= 20 and float(np.percentile(cut, 98)) < sub_wm.FAINT:
            extra.add(k)
    if st is not None:
        extra |= st.check([b['t'] for b in boxes], t)
    bad = sub_wm.drop(boxes, extra)
    for k, (box, txt, sc) in enumerate(zip(r.boxes, r.txts, r.scores)):
        if k in bad:
            continue
        txt = sub_wm.strip_bits(txt)
        if sc < 0.6 or not txt.strip():
            continue
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        cx = (min(xs) + max(xs)) / 2
        if abs(cx - w / 2) > w * 0.2:
            continue
        out.append((txt.strip(), float(min(ys) + max(ys)) / 2 / h, float(max(ys) - min(ys)) / h))
    return sorted(out, key=lambda x: x[1])


def _detect_band(url, hdr, W, H, dur):
    """Lấy ~16 khung rải khắp phim, nửa dưới khung hình ⇒ chỗ dòng chữ Trung căn giữa hay nằm nhất."""
    ys = []
    for k in range(16):
        t = dur * (k + 0.5) / 16
        for _, img in _frames(url, hdr, W, H, (0.5, 1.0), ss=t, n=1):
            for txt, yc, hh in _read(img):
                if CJK.search(txt):
                    ys.append((0.5 + yc * 0.5, hh * 0.5))
    if len(ys) < 3:
        return BAND
    # phụ đề luôn nằm 1 chỗ ⇒ lấy vị trí giữa (trung vị), chừa thêm ~1 dòng phòng câu dài xuống 2 dòng
    tops = sorted(y - h / 2 for y, h in ys)
    top = tops[len(tops) // 2]
    return round(max(0.5, top - 0.08), 3), 1.0


def _mask(img):
    """Chữ phụ đề trắng ⇒ điểm sáng; dải đáy giống hệt khung trước ⇒ khỏi OCR lại."""
    g = img[:, :, 1] if img.ndim == 3 else img
    small = g[::4, ::4]
    return small > 200


class Reader:
    """Đọc từng khung dải phụ đề ⇒ (zh, en, y_trên_cùng). Khung không có chữ trắng / giống khung trước ⇒ khỏi OCR."""

    def __init__(self, band, lock=None):
        self.band, self.lock, self.prev_m, self.prev_r = band, lock, None, ('', '', None)
        import sub_wm
        self.st = sub_wm.Static()  # chữ đứng yên suốt phim ⇒ logo (học dần trong lúc đọc)

    def row(self, img, t=0.0):
        band = self.band
        m = _mask(img)
        if np.count_nonzero(m) < 15:  # không có điểm trắng nào ra hình chữ ⇒ không có phụ đề, khỏi OCR
            r = ('', '', None)
        elif self.prev_m is not None and np.count_nonzero(m ^ self.prev_m) <= max(20, m.size * 0.002):
            r = self.prev_r
        else:
            if self.lock:
                with self.lock:
                    lines = _read(img, self.st, t)
            else:
                lines = _read(img, self.st, t)
            zh, en = [], []
            for x in lines:
                mm = CJK_END.match(x[0]) if CJK.search(x[0]) else None
                if mm:  # OCR gộp dòng Trung + đầu dòng Anh vào 1 ô ⇒ tách
                    zh.append(mm.group(1).strip())
                    if LATIN.search(mm.group(2)):
                        en.append(mm.group(2).strip())
                elif LATIN.search(x[0]):
                    en.append(x[0])
            zh, en = ''.join(zh), ' '.join(en)
            ys = [band[0] + x[1] * (band[1] - band[0]) - x[2] * (band[1] - band[0]) / 2 for x in lines]
            r = (zh, en, min(ys) if ys else None)
        self.prev_m, self.prev_r = m, r
        return r


def ocr_video(url, hdr, W, H, dur, band, log=print):
    rows, rd, t0 = [], Reader(band), time.time()
    for t, img in _frames(url, hdr, W, H, band):
        rows.append((t, *rd.row(img, t)))
        if len(rows) % (FPS * 30) == 0:
            log(f'    OCR {t:6.0f}s / {dur:.0f}s  ({time.time() - t0:.0f}s)')
    return rows


# ---------------------------------------------------------------- gộp câu
def _key(zh, en):
    return PUNCT.sub('', zh) or PUNCT.sub('', en).lower()


def _same(a, b):
    return a and b and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.7)


def segments(rows, fps=FPS):
    segs, cur = [], None
    for i, (t, zh, en, y) in enumerate(rows):
        k = _key(zh, en)
        if cur and _same(k, cur['key']):
            cur['end'] = t + 1 / fps
            cur['var'].append((zh, en))
            if y is not None:
                cur['ys'].append(y)
            continue
        # 1 khung OCR trượt (trống) giữa 2 khung cùng câu ⇒ bỏ qua khung đó
        if cur and not k and i + 1 < len(rows) and _same(_key(*rows[i + 1][1:3]), cur['key']):
            continue
        if cur:
            segs.append(cur)
        cur = {'key': k, 'start': t, 'end': t + 1 / fps, 'var': [(zh, en)], 'ys': [y] if y is not None else []} if k else None
    if cur:
        segs.append(cur)
    out = []
    for s in segs:
        if s['end'] - s['start'] < 0.4:
            continue
        if not any(CJK.search(v[0]) for v in s['var']) and len(re.findall(r'[A-Za-z]', ' '.join(v[1] for v in s['var']))) < 4:
            continue  # chỉ có mẩu chữ Latin ngắn (sót logo "com", "A"...) ⇒ rác
        # chữ OCR lệch giữa các khung ⇒ lấy bản hay gặp nhất
        zh = max(set(v[0] for v in s['var']), key=[v[0] for v in s['var']].count)
        en = max(set(v[1] for v in s['var']), key=[v[1] for v in s['var']].count)
        y = sorted(s['ys'])[len(s['ys']) // 2] if s['ys'] else None
        out.append({'start': round(s['start'], 2), 'end': round(s['end'], 2), 'zh': zh, 'en': en, 'y': y})
    # câu liền nhau sát giờ ⇒ nối khít (khỏi nháy)
    for a, b in zip(out, out[1:]):
        if 0 < b['start'] - a['end'] < 0.4:
            a['end'] = b['start']
    return out


# ---------------------------------------------------------------- dịch
# Google Dịch cổng web (gweb.py: cổng "Dịch trang này" của Chrome — khó bị chặn hơn cổng gtx; hỏng thì tự về gtx)
import gweb  # noqa: E402


def _batch(texts, sl):
    return gweb.translate(texts, sl)


def translate(segs):
    zi = [i for i, s in enumerate(segs) if s['zh']]
    ei = [i for i, s in enumerate(segs) if not s['zh'] and s['en']]
    for idx, sl, f in ((zi, 'zh-CN', 'zh'), (ei, 'en', 'en')):
        if idx:
            for i, v in zip(idx, _batch([segs[i][f] for i in idx], sl)):
                segs[i]['vi'] = v
    return segs


# ---------------------------------------------------------------- ghi
def _ts(t):
    h, t = divmod(t, 3600)
    m, s = divmod(t, 60)
    return f'{int(h):02d}:{int(m):02d}:{s:06.3f}'


def write(iid, it, segs, band):
    os.makedirs(SUB_DIR, exist_ok=True)
    with open(os.path.join(SUB_DIR, f'{iid}.json'), 'w', encoding='utf-8') as f:
        json.dump({'id': iid, 'title': it.get('title'), 'band': band, 'made': int(time.time()), 'segs': segs},
                  f, ensure_ascii=False, indent=0)
    lines = ['WEBVTT', '']
    for k, s in enumerate(segs, 1):
        if not s.get('vi') or (not s.get('zh') and len(re.findall(r'[A-Za-z]', s.get('en') or '')) < 4):
            continue
        # Đặt chữ Việt đúng chỗ dòng phụ đề cũ (nền tối của web che dòng cũ); thiếu vị trí ⇒ để trình duyệt tự xếp đáy
        pos = f' line:{max(0, min(95, s["y"] * 100 - 1)):.1f}% align:center' if s.get('y') is not None else ''
        lines += [str(k), f'{_ts(s["start"])} --> {_ts(s["end"])}{pos}', s['vi'], '']
    p = os.path.join(SUB_DIR, f'{iid}.vtt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return p


def run(iid, retranslate=False, log=print, rewrite=False):
    jp = os.path.join(SUB_DIR, f'{iid}.json')
    kind, it = mp.find_item(iid)
    if not it:
        raise SystemExit(f'[!] Không thấy video {iid}')
    log(f'▶ {iid}  {it.get("title")}')
    if retranslate or rewrite:
        with open(jp, encoding='utf-8') as f:
            d = json.load(f)
        if d.get('live'):  # lưu từ dịch trực tiếp trên web (media_proxy.sub_live_save) ⇒ chỉ có đoạn đã xem, để server lo
            log('    bỏ qua: phụ đề lưu từ dịch trực tiếp (chạy không --rewrite để OCR cả phim)')
            return None
        segs, band = d['segs'], d['band']
        if rewrite:
            p = write(iid, it, segs, band)
            log(f'    ✔ {p}')
            return p
    else:
        it, url, hdr = _source(iid)
        W, H, dur = _probe(url, hdr)
        band = _detect_band(url, hdr, W, H, dur)
        log(f'    {W}x{H}, {dur:.0f}s, dải phụ đề {band[0]:.2f}–{band[1]:.2f}')
        segs = segments(ocr_video(url, hdr, W, H, dur, band, log))
        log(f'    {len(segs)} câu')
    translate(segs)
    p = write(iid, it, segs, band)
    log(f'    ✔ {p}')
    return p


if __name__ == '__main__':
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='Phụ đề tiếng Việt cho video có phụ đề cứng (OCR + Google Dịch)')
    ap.add_argument('ids', nargs='*', help='id video (link web #/video/watch/<id>) hoặc cả link')
    ap.add_argument('--retranslate', action='store_true', help='chỉ dịch lại từ Media/sub/<id>.json')
    ap.add_argument('--rewrite', action='store_true', help='chỉ ghi lại .vtt (sau khi sửa tay trong .json)')
    ap.add_argument('--rewrite-all', action='store_true', help='ghi lại .vtt mọi phim đã làm')
    a = ap.parse_args()
    ids = [re.search(r'([0-9a-f]{12})\s*$', x.strip().rstrip('/')) or x for x in a.ids]
    ids = [x.group(1) if hasattr(x, 'group') else x for x in ids]
    if a.rewrite_all:
        ids, a.rewrite = sorted(n[:-5] for n in os.listdir(SUB_DIR) if n.endswith('.json')), True
    if not ids:
        ap.error('cần id video')
    for x in ids:
        run(x, a.retranslate, rewrite=a.rewrite)
