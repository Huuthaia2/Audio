# -*- coding: utf-8 -*-
"""
Phụ đề Việt làm trước cho phim JAV (2026-12-24) — chạy ngầm trong server (PC lẫn điện thoại: chỉ cần requests).

Phim JAV có mã (SOE-503…) ⇒ subtitlecat.com hầu như có sẵn phụ đề ⇒ khỏi đọc chữ trên hình (Lens / OCR). Cách làm giống
userscript SubViet (file _sub): tìm theo mã, chọn bản tốt nhất (gốc tiếng Anh > bản dịch sang tiếng Anh > bản Việt có sẵn),
dịch sang tiếng Việt theo ngữ cảnh (gweb.translate_ctx, mỗi lần CH câu kèm vài câu trước lấy mạch).

Đi chung đường với dịch trước (sub_ahead): web hỏi GET /media/sub/ahead/<id>?t=<giây đang xem> mỗi ~3s ⇒ ping() ⇒ dịch từ
đoạn đang xem trở đi trước, xong vòng lại phần đầu; mỗi đoạn gộp vào Media/sub/<id>.vtt (media_proxy.sub_merge, "live") ⇒
web thấy made đổi thì tải lại. Dịch xong cả phim ⇒ ghi lại thành file làm sẵn (không live) ⇒ web coi là đủ, thôi hỏi.
"""
import html
import json
import os
import re
import threading
import time
from urllib.parse import urljoin, quote

import requests

import gweb
import media_proxy as mp

JAV_SRCS = {'javcc', 'javhdnow'}  # nguồn chỉ có phim JAV ⇒ tìm phụ đề theo mã
SC = 'https://www.subtitlecat.com/'
CH, PREV = 40, 4              # câu mỗi lần dịch, câu trước gửi kèm lấy mạch
MAX_JOBS = 2
NONE_TTL = 6 * 3600           # không tìm thấy ⇒ nhớ 6 giờ, khỏi tìm lại liên tục
NET_WAIT = 10                 # subtitlecat / mạng lỗi ⇒ KHÔNG phải "không có": nghỉ 10s rồi tìm lại (web vẫn hỏi tiếp)
_BAD = re.compile(r'^(video|movie|watch|page|part|vol|hd|fhd|uncensored|mosaic|reducing|leak|leaked|censored|sub|vi|en|ja|ltx)$', re.I)
_s = requests.Session()
_jobs, _none, _lock = {}, {}, threading.Lock()


def code_of(it):
    """Mã phim: đuôi link trang (javcc.me/soe-503-rm) rồi tới tên."""
    for text in ((it.get('page') or '').rstrip('/').rsplit('/', 1)[-1], it.get('title') or ''):
        for m in re.finditer(r'\b([a-z]{2,6})[-_ ]?(\d{2,5})\b', text, re.I):
            if not _BAD.match(m.group(1)):
                return f'{m.group(1)}-{m.group(2)}'.upper()
    return None


def is_jav(it):
    return bool(it) and it.get('src') in JAV_SRCS and bool(code_of(it))


def _get(url, binary=False):
    # subtitlecat chập chờn (2026-12-25: cùng trang lúc 0,4s, lúc 8s, lúc treo hẳn) ⇒ bỏ sớm, gọi lại; lần cuối chờ lâu
    for wait in (6, 10, 25):
        try:
            r = _s.get(url, headers={'User-Agent': mp.UA}, timeout=wait)
            if r.status_code < 500 or wait == 25:
                break
        except requests.RequestException:
            if wait == 25:
                raise
    r.raise_for_status()
    return r.content if binary else r.text


def search(code):
    """Kết quả tìm trên subtitlecat, tốt nhất trước (chấm điểm như SubViet scSearch)."""
    page = _get(SC + 'index.php?search=' + quote(code))
    want = re.sub(r'[-_\s]', '', code).lower()
    out = []
    for row in re.findall(r'<tr>(.*?)</tr>', page, re.S):
        a = re.search(r'<a href="([^"]*subs/[^"]+)">(.*?)</a>\s*(\([^)]*\))?', row, re.S)
        if not a:
            continue
        title = html.unescape(re.sub(r'<[^>]+>', '', a.group(2))).strip()
        norm = re.sub(r'[-_\s]', '', title).lower()
        if want not in norm:
            continue
        frm = a.group(3) or ''
        nums = [int(x) for x in re.findall(r'metric-value">(\d+)', row)]
        dls, langs = (nums[0] if nums else 0), (nums[1] if len(nums) > 1 else 0)
        score = 100 if norm == want else 40 if norm.startswith(want) else 0
        # gốc tiếng Anh ⇒ dịch 1 lần; bản "from Chinese" đã qua máy dịch ⇒ câu cụt (đo SOE-503: 'To' / 'Thầy' rời)
        score += 65 if re.search(r'from English', frm, re.I) or re.search(r'\b(eng|en)\b', title, re.I) else \
            25 if re.search(r'from Japanese', frm, re.I) else 0
        score += 15 if 'Rated good' in row else 0
        score += (10 if langs >= 5 else 0) + min(10, dls / 20)
        out.append({'title': title, 'url': urljoin(SC, html.unescape(a.group(1))), 'from': frm, 'score': score})
    return sorted(out, key=lambda x: -x['score'])


def detail(cand):
    """Trang 1 phụ đề ⇒ (link srt, ngôn ngữ nguồn để dịch). Gốc tiếng Anh > bản tiếng Anh > bản Việt có sẵn (không dịch)."""
    page = _get(cand['url'])
    link = lambda lang: (lambda m: urljoin(SC, html.unescape(m.group(1))) if m else None)(
        re.search(rf'id="download_{lang}"[^>]*href="([^"]+)"', page))
    orig = re.search(r"translate_from_server_folder\('[^']*',\s*'([^']+)',\s*'([^']+)'\)", page)
    if orig and re.search(r'from English', cand['from'], re.I):
        return urljoin(SC, html.unescape(orig.group(2).rstrip('/') + '/' + orig.group(1))), 'en'
    if link('en'):
        return link('en'), 'en'
    if link('vi'):
        return link('vi'), 'vi'
    if orig:
        return urljoin(SC, html.unescape(orig.group(2).rstrip('/') + '/' + orig.group(1))), 'auto'
    return None, None


def _decode(b):
    for enc in ('utf-8-sig', 'shift_jis', 'gbk', 'cp1252'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode('utf-8', 'replace')


def parse_srt(txt):
    out = []
    for blk in re.split(r'\n\s*\n', txt.replace('\r', '')):
        m = re.search(r'(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})', blk)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = blk[m.end():].strip().split('\n')
        t = ' '.join(re.sub(r'<[^>]+>|\{\\[^}]*\}', '', html.unescape(x)).strip() for x in body if x.strip())
        if t:
            out.append({'start': round(s, 2), 'end': round(max(e, s + 0.3), 2), 'src': t})
    return sorted(out, key=lambda x: x['start'])


def _paths(iid):
    d = os.path.join(mp.MEDIA_DIR, 'sub')
    return os.path.join(d, iid + '.json'), os.path.join(d, iid + '.vtt')


def _made_full(iid):
    """File đã làm sẵn (không live) ⇒ made, không thì None."""
    try:
        with open(_paths(iid)[0], encoding='utf-8') as f:
            d = json.load(f)
        return None if d.get('live') else d.get('made', 1)
    except (OSError, ValueError):
        return None


def _finish(iid, code, label):
    """Dịch xong cả phim ⇒ file làm sẵn: json live=False, vtt bỏ dòng NOTE live (web coi là đủ, thôi dịch / hỏi)."""
    jp, vp = _paths(iid)
    with mp._sub_lock:
        try:
            with open(jp, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        d.update(live=False, made=int(time.time()), src='subtitlecat', code=code, label=label)
        with open(jp + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=0)
        os.replace(jp + '.tmp', jp)
        lines = ['WEBVTT', '']
        for k, s in enumerate(d.get('segs') or [], 1):
            lines += [str(k), f'{mp._ts(s["start"])} --> {mp._ts(s["end"])}', s['vi'], '']
        with open(vp + '.tmp', 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        os.replace(vp + '.tmp', vp)


def _run(iid, it, j):
    code = code_of(it)
    try:
        cands = search(code)
        url = lang = None
        for c in cands[:4]:
            url, lang = detail(c)
            if url:
                j['label'] = c['title']
                break
        if not url:
            raise LookupError('subtitlecat không có phụ đề ' + code)
        cues = parse_srt(_decode(_get(url, binary=True)))
        if len(cues) < 5:
            raise LookupError('phụ đề rỗng')
    except Exception as e:
        j['err'] = str(e)[:120]
        with _lock:
            _none[iid] = (time.time(), j['err'], isinstance(e, LookupError))
        print(f'[jav_sub] {iid} {code}: {e}')
        return
    dur = max(c['end'] for c in cues) + 1
    j['dur'] = dur
    chunks = [cues[i:i + CH] for i in range(0, len(cues), CH)]
    # đoạn k phủ từ câu đầu của nó tới câu đầu đoạn sau (khoảng lặng giữa 2 đoạn cũng tính là đã có)
    span = [(0.0 if k == 0 else ch[0]['start'], chunks[k + 1][0]['start'] if k + 1 < len(chunks) else dur)
            for k, ch in enumerate(chunks)]
    done = set()
    print(f'[jav_sub] {iid} {code}: {len(cues)} câu ({lang}) — {j.get("label")}')
    while len(done) < len(chunks) and not j['stop']:
        want = j['want']
        k0 = next((k for k, (a, b) in enumerate(span) if a <= want < b), 0)
        k = next((x % len(chunks) for x in range(k0, k0 + len(chunks)) if x % len(chunks) not in done), None)
        if k is None:
            break
        ch = chunks[k]
        if lang == 'vi':
            vi = [c['src'] for c in ch]
        else:
            prev = [c['src'] for c in chunks[k - 1][-PREV:]] if k else []
            try:
                vi = gweb.translate_ctx([c['src'] for c in ch], lang, prev)
            except Exception as e:
                j['err'] = str(e)[:120]
                time.sleep(5)
                continue
        # sub_clean bỏ câu 'en' không có chữ Latin (rác OCR) ⇒ bản gốc tiếng Nhật / Trung thì để bản dịch vào 'en'
        segs = [{'start': c['start'], 'end': c['end'], 'zh': '', 'vi': v, 'y': None,
                 'en': c['src'] if len(re.findall(r'[A-Za-z]', c['src'])) >= 2 else v}
                for c, v in zip(ch, vi) if v]
        mp.sub_merge(iid, segs, [[round(span[k][0], 2), round(span[k][1], 2)]], dur)
        done.add(k)
        j['err'] = ''
    if len(done) == len(chunks):
        _finish(iid, code, j.get('label') or '')
        print(f'[jav_sub] {iid} {code}: xong')


def _ahead(iid, t):
    """Giây đầu tiên ≥ t chưa có câu dịch (để web hiện 'trước mm:ss')."""
    try:
        with open(_paths(iid)[0], encoding='utf-8') as f:
            cov = json.load(f).get('cover') or []
    except (OSError, ValueError):
        return t
    moved = True
    while moved:
        moved = False
        for a, b in cov:
            if a - 0.5 <= t < b - 0.5:
                t, moved = b, True
    return t


def ping(iid, it, t):
    if _made_full(iid):
        return {'ok': False, 'why': 'đã có phụ đề làm sẵn'}
    now = time.time()
    with _lock:
        n = _none.get(iid)
        if n and n[2] and now - n[0] < NONE_TTL:
            return {'ok': False, 'why': n[1], 'none': True}
        if n and not n[2] and now - n[0] < NET_WAIT:
            return {'ok': True, 'made': 0, 'pos': t, 'err': n[1], 'find': True}
        j = _jobs.get(iid)
        if not j or not j['th'].is_alive():
            alive = [k for k, x in _jobs.items() if x['th'].is_alive()]
            for k in sorted(alive, key=lambda k: _jobs[k]['ping'])[:max(0, len(alive) - MAX_JOBS + 1)]:
                _jobs[k]['stop'] = True
            j = {'want': t, 'ping': now, 'stop': False, 'err': '', 'dur': 0}
            j['th'] = threading.Thread(target=_run, args=(iid, it, j), daemon=True, name=f'jav-sub-{iid}')
            _jobs[iid] = j
            j['th'].start()
        j['want'], j['ping'] = t, now
    try:
        with open(_paths(iid)[0], encoding='utf-8') as f:
            made = json.load(f).get('made', 0)
    except (OSError, ValueError):
        made = 0
    return {'ok': True, 'made': made, 'pos': round(_ahead(iid, t), 1), 'err': j['err'], 'find': not made}
