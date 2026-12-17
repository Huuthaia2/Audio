# -*- coding: utf-8 -*-
"""
Dịch trước phụ đề khi đang xem (2026-12-12) — chạy ngầm trong server PC.

Dịch trực tiếp (Lens, media.js mLiveSub) luôn trễ ~1–2s vì phải đợi câu hiện lên rồi mới chụp gửi đi. Ở đây server tự đọc
trước đoạn phim SẮP xem: ffmpeg đọc thẳng link HLS từ chỗ đang xem trở đi ⇒ RapidOCR (video_sub.Reader, ~7 lần tốc độ
phát) ⇒ Google Dịch cổng web ⇒ cứ vài giây phim lại gộp vào Media/sub/<id>.vtt (media_proxy.sub_merge, chung file với
dịch trực tiếp). Web hỏi GET /media/sub/ahead/<id>?t=<giây đang xem> mỗi ~3s: thấy file đổi (made) ⇒ tải lại ⇒ câu có
sẵn trước khi xem tới, khớp giờ; dịch trực tiếp chỉ còn lo vài giây đầu / sau khi tua.

- Chỉ đọc trước tối đa AHEAD giây so với chỗ đang xem; tua ⇒ chạy lại từ chỗ mới; đoạn đã có trong file ⇒ nhảy qua.
- Web thôi hỏi IDLE giây (đóng phim / dừng lâu) ⇒ dừng. Tối đa MAX_JOBS phim cùng lúc.
- Phim có phụ đề làm sẵn (video_sub.py, không live) ⇒ không chạy. Máy không có numpy / rapidocr / ffmpeg (điện thoại) ⇒
  ok:false, web chỉ dịch trực tiếp như cũ.
"""
import json
import os
import shutil
import threading
import time

import media_proxy as mp

AHEAD = 480        # đọc trước tối đa 8 phút
IDLE = 45          # web không hỏi 45s ⇒ dừng
CHUNK0, CHUNK = 5, 15   # giây phim mỗi lần lưu (lần đầu ngắn ⇒ web có câu sớm)
MAX_JOBS = 2
LEAD = 4           # giây
BAND = (0.70, 1.0)  # dải đáy khung hình chứa phụ đề — trùng media.js SUB_Y0 (dịch trực tiếp)

_jobs = {}
_lock = threading.Lock()
_ocr_lock = threading.Lock()   # 1 bộ RapidOCR dùng chung ⇒ mỗi lúc 1 khung
_ok = None


def available():
    global _ok
    if _ok is None:
        try:
            import numpy  # noqa: F401
            import rapidocr  # noqa: F401
            _ok = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
        except Exception as e:
            print(f'[sub-ahead] không chạy được: {e}')
            _ok = False
    return _ok


def _load(iid):
    try:
        with open(os.path.join(mp.MEDIA_DIR, 'sub', iid + '.json'), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _cover(iid):
    d = _load(iid)
    return [tuple(x) for x in (d or {}).get('cover', [])]


def _next_gap(cov, t, dur):
    """Giây đầu tiên ≥ t chưa có phụ đề (nhảy qua các đoạn đã lưu)."""
    moved = True
    while moved:
        moved = False
        for a, b in cov:
            if a - 0.5 <= t < b - 0.5:
                t, moved = b, True
    return None if dur and t >= dur - 0.5 else t


def ping(iid, t):
    if not available():
        return {'ok': False, 'why': 'máy chủ không có OCR'}
    d = _load(iid)
    if d and not d.get('live'):
        return {'ok': False, 'why': 'đã có phụ đề làm sẵn'}
    now = time.time()
    with _lock:
        j = _jobs.get(iid)
        if not j or not j['th'].is_alive():
            alive = [k for k, x in _jobs.items() if x['th'].is_alive()]
            for k in sorted(alive, key=lambda k: _jobs[k]['ping'])[:max(0, len(alive) - MAX_JOBS + 1)]:
                _jobs[k]['stop'] = True     # quá nhiều phim ⇒ dừng phim lâu không ai hỏi nhất
            j = {'want': t, 'ping': now, 'pos': t, 'stop': False, 'err': '', 'dur': 0}
            j['th'] = threading.Thread(target=_run, args=(iid, j), daemon=True, name=f'sub-ahead-{iid}')
            _jobs[iid] = j
            j['th'].start()
        j['want'], j['ping'] = t, now
        return {'ok': True, 'made': (d or {}).get('made', 0), 'pos': round(j['pos'], 1), 'err': j['err']}


def _run(iid, j):
    try:
        import video_sub as vs
        it, url, hdr = vs._source(iid)
        W, H, dur = vs._probe(url, hdr)
        j['dur'] = dur
        tries = 0
        while not j['stop'] and time.time() - j['ping'] < IDLE:
            # ffmpeg mở link + tua mất ~2–4s ⇒ bắt đầu trước chỗ đang xem LEAD giây (mấy giây ngay trước mắt dịch trực tiếp lo)
            start = _next_gap(_cover(iid), j['want'] + LEAD, dur)
            if start is None or start > j['want'] + AHEAD - 60:
                time.sleep(2)   # đã đủ / đã đọc trước xa ⇒ đợi người xem tới
                continue
            n = _scan(vs, iid, url, hdr, W, H, dur, start, j)
            if n == 0:   # không ra khung nào ⇒ link hết hạn? lấy link mới 1 lần
                tries += 1
                if tries > 2:
                    j['err'] = 'không đọc được video'
                    break
                mp.RESOLVED.pop(iid, None)
                it, url, hdr = vs._source(iid)
            else:
                tries = 0
    except SystemExit as e:
        j['err'] = str(e)
    except Exception as e:
        j['err'] = f'{type(e).__name__}: {e}'
        print(f'[sub-ahead] {iid}: {j["err"]}')


def _flush(vs, iid, rows, a, b, dur):
    """rows (giây, zh, en, y) của đoạn [a, b] ⇒ câu ⇒ dịch ⇒ gộp vào file."""
    segs = vs.segments(rows)
    for s in segs:
        s['end'] = min(s['end'], b)
    vs.translate(segs)
    segs = [{**s, 'y': (s['y'] - 0.01) if s.get('y') is not None else None} for s in segs if s.get('vi')]
    mp.sub_merge(iid, segs, [[round(a, 2), round(b, 2)]], dur)


def _scan(vs, iid, url, hdr, W, H, dur, start, j):
    """Đọc từ `start` tới khi: đọc trước đủ xa / gặp đoạn đã có / người xem tua / hết phim. Trả số khung đã đọc."""
    rd, rows, a, n, chunk = vs.Reader(BAND, _ocr_lock), [], start, 0, CHUNK0
    cov = _cover(iid)
    t = start
    gen = vs._frames(url, hdr, W, H, BAND, ss=start)
    try:
        for t, img in gen:
            n += 1
            j['pos'] = t
            row = rd.row(img, t)
            rows.append((t, *row))
            want = j['want']
            stop = (j['stop'] or time.time() - j['ping'] > IDLE
                    or t > want + AHEAD                                   # đọc trước đủ xa
                    or want > t + 2                                       # người xem đã vượt (tua tới)
                    or (want < start - 1 and (_next_gap(cov + [(start, a)], want, dur) or a) < start - 1)  # tua lùi tới đoạn chưa có
                    or any(x - 0.5 <= t < y - 0.5 for x, y in cov))      # tới đoạn đã có
            if stop or (t - a >= chunk and not row[0] and not row[1]) or t - a >= chunk * 3:
                b = t + 1 / vs.FPS
                if t - a >= 0.5:
                    _flush(vs, iid, rows, a, b, dur)
                rows, a, chunk = [], b, CHUNK
                if stop:
                    return n
    finally:
        gen.close()  # dừng ffmpeg
    if rows and dur and t >= dur - 1.5:   # hết phim
        _flush(vs, iid, rows, a, dur, dur)
    elif rows and t - a >= 0.5:
        _flush(vs, iid, rows, a, t + 1 / vs.FPS, dur)
    return n
