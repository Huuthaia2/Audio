# -*- coding: utf-8 -*-
"""
Tìm tiếng Việt ra mọi thứ tiếng, cả 3 mode Truyện / Hình ảnh / Video (2026-12-23): GET /media/find?q=mẹ kế
⇒ {"alts": [câu tìm bằng Trung, Nhật, Hàn, Anh], "video": [id], "img": [id], "story": [uid]}

Bảng tra nằm trên ĐĨA (find_data/<loại>.txt, 1 dòng / mục), tìm = đọc lướt từng dòng ⇒ server A10 (1,8 GB) không tốn RAM.
Bảng dựng ở tiến trình riêng (python kho_find.py <loại>), tự dựng lại khi danh mục / bản dịch (Media/vi) đổi.
Cột: id, P = mọi chữ bỏ dấu (như mSearchNorm của web), A = chữ tiếng Việt CÓ dấu (tên gốc hoặc bản dịch), V = A bỏ dấu, O = tên + tag gốc.
"""
import json
import mmap
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata

import media_proxy
import tr_vi

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'find_data')
WEB = os.environ.get('KHO_WEB_DIR') or media_proxy.BASE_DIR
KINDS = ('video', 'img', 'story')
_lock = threading.Lock()


def plain(s):
    s = re.sub('[\u0300-\u036f]', '', unicodedata.normalize('NFD', s))
    return s.replace('đ', 'd').replace('Đ', 'd').lower()


def words(s):
    """Chữ thường, dấu câu ⇒ 1 khoảng trắng, có khoảng trắng 2 đầu (so nguyên từ bằng ' từ ')."""
    return ' ' + ' '.join(re.sub(r'[\W_]+', ' ', unicodedata.normalize('NFC', s).lower()).split()) + ' '


def _files(kind):
    fs = [os.path.join(WEB, 'stories.json')] if kind == 'story' else media_proxy.KINDS[kind]._files()
    return fs + [tr_vi.path(media_proxy.MEDIA_DIR)]


def _sig(kind):
    return json.dumps(sorted(media_proxy.HIDE_SRCS) + [(os.path.basename(f), int(os.path.getmtime(f)), os.path.getsize(f)) for f in _files(kind) if os.path.exists(f)])


def _items(kind):
    if kind == 'story':
        with open(_files(kind)[0], encoding='utf-8') as f:
            d = json.load(f)
        for s in d['stories']:
            tags = [d['tags'][t] if isinstance(t, int) else t for t in s.get('tags') or []]
            yield s['uid'], s['title'], tags, [s.get('file'), s.get('author')]
        return
    seen = {}
    for f in _files(kind)[:-1]:   # file sau đè file trước, _del = xoá (như media_proxy._build_index)
        with open(f, encoding='utf-8') as fh:
            for line in fh:
                try:
                    it = json.loads(line)
                    iid = it['id']
                except (ValueError, KeyError, TypeError):
                    continue
                seen.pop(iid, None)
                if it.get('_del') or it.get('src') in media_proxy.HIDE_SRCS:
                    continue
                ex = [it.get('src'), it.get('folder'), it.get('series')]
                for k in ('authors', 'translators', 'studio'):
                    v = it.get(k)
                    ex += v if isinstance(v, list) else [v]
                seen[iid] = (str(it.get('title') or ''), [t for t in it.get('tags') or [] if isinstance(t, str)], ex)
    for iid, v in seen.items():
        yield (iid, *v)


def build(kind):
    sig, vi = _sig(kind), tr_vi.load(media_proxy.MEDIA_DIR)
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, kind + '.txt')
    with open(p + '.tmp', 'w', encoding='utf-8', newline='\n') as f:
        f.write(sig + '\n')
        for iid, title, tags, extra in _items(kind):
            src = [title, *tags]
            a = words(' | '.join(x if tr_vi.VI.search(x) else vi.get(tr_vi.key(x), '') for x in src))
            o = words(' | '.join(x for x in src if not tr_vi.VI.search(x)))
            pl = plain(' '.join([*src, *(str(x) for x in extra if x)]))
            f.write('\t'.join((iid, ' '.join(pl.split()), a, plain(a), o)) + '\n')
    for i in range(20):
        try:
            return os.replace(p + '.tmp', p)
        except PermissionError:   # Windows: đang có lượt tìm đọc file này
            time.sleep(0.5)
    raise PermissionError(p)


def ready(wait=True):
    """Bảng cũ ⇒ dựng lại ở tiến trình riêng, trong lúc đó vẫn tìm bằng bảng cũ; chưa có bảng nào ⇒ chờ dựng."""
    old = []
    for k in KINDS:
        p = os.path.join(OUT, k + '.txt')
        try:
            with open(p, encoding='utf-8') as f:
                if f.readline().rstrip('\n') != _sig(k):
                    old.append(k)
        except OSError:
            old.append(k)
    if not old:
        return
    miss = [k for k in old if not os.path.exists(os.path.join(OUT, k + '.txt'))]
    if not miss and (media_proxy._add['run'] or _lock.locked()):   # đang quét (danh mục còn đổi nữa) / đang dựng rồi
        return
    t = threading.Thread(target=_rebuild, daemon=True)
    t.start()
    if miss and wait:
        t.join(90)


def _rebuild():
    with _lock:
        for k in KINDS:   # xét lại trong khoá: lượt trước có thể vừa dựng xong
            p = os.path.join(OUT, k + '.txt')
            try:
                with open(p, encoding='utf-8') as f:
                    if f.readline().rstrip('\n') == _sig(k):
                        continue
            except OSError:
                pass
            r = subprocess.run([sys.executable, os.path.abspath(__file__), k], creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                               env=dict(os.environ, KHO_MEDIA_DIR=media_proxy.MEDIA_DIR, PYTHONIOENCODING='utf-8'))
            if r.returncode:
                print(f'[find] dựng bảng {k} lỗi, mã {r.returncode}')


def start():
    """Server vừa bật ⇒ dựng sẵn (sau khi nạp danh mục xong) cho lần tìm đầu khỏi chờ."""
    def go():
        time.sleep(45)
        ready(wait=False)
    threading.Thread(target=go, daemon=True).start()


def find(q):
    q = unicodedata.normalize('NFC', q).strip()[:100]
    ws = [w for w in q.lower().split() if words(w).strip()]   # bỏ từ chỉ có dấu câu
    if not ws:
        return {'q': q, 'alts': [], **{k: [] for k in KINDS}}
    alts = []
    if tr_vi.VI.search(q):   # có dấu ⇒ chắc là tiếng Việt; không dấu thì Google dịch bừa
        try:
            alts = tr_vi.alts(q)
        except Exception as e:
            print(f'[find] dịch câu tìm lỗi: {e}')
    ready()
    # tiếng Trung / Nhật viết liền ⇒ chứa là khớp; Hàn / Anh ⇒ khớp từ đầu từ
    al = [(w.strip() if tr_vi.HAN.search(w) or tr_vi.KANA.search(w) else w[:-1]).encode() for w in map(words, alts) if w.strip()]
    tests = []
    for i, w in enumerate(ws):
        last = i == len(ws) - 1   # từ cuối có thể đang gõ dở ⇒ khớp đầu từ
        a = words(w)
        if tr_vi.VI.search(w):
            tests.append((None, (a[:-1] if last else a).encode()))
        else:
            tests.append((plain(w).encode(), (plain(a)[:-1] if last else plain(a)).encode()))
    phrase = (' ' + plain(q)).encode() if len(ws) > 1 else None   # tên / tag gốc viết không dấu ("me ke")
    # dòng đáng xét = có từ dài nhất / cả cụm / câu tiếng khác. Tìm thẳng trong file bằng mmap.find (C) rồi mới tách cột:
    # A10 đọc từng dòng bằng Python mất > 4 giây
    p, w = max(tests, key=lambda t: len(t[1]))
    need = {w, *al} | ({p} if p else set()) | ({phrase[1:]} if phrase else set())
    out = {'q': q, 'alts': alts}
    for k in KINDS:
        ids = out[k] = []
        try:
            f = open(os.path.join(OUT, k + '.txt'), 'rb')
        except OSError:
            continue
        with f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            head, hit = m.find(b'\n') + 1, {}
            for n in need:
                at = m.find(n, head)
                while at >= 0:
                    end = m.find(b'\n', at)
                    hit[m.rfind(b'\n', 0, at) + 1] = end
                    at = m.find(n, end)
            for at in sorted(hit):
                c = m[at:hit[at]].split(b'\t')
                if len(c) != 5:
                    continue
                if all((w in c[2]) if p is None else (p in c[1] or w in c[3]) for p, w in tests) \
                        or (phrase and phrase in b' ' + c[1]) or any(x in c[4] for x in al):
                    ids.append(c[0].decode())
    return out


if __name__ == '__main__':
    build(sys.argv[1])
