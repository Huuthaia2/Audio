# -*- coding: utf-8 -*-
"""
Dịch sẵn tiêu đề + tag Video / Hình ảnh sang tiếng Việt (2026-12-23) ⇒ web gõ tiếng Việt tìm ra cả mục Trung / Nhật / Hàn / Thái / Anh.

Media/vi/title.jsonl   mỗi dòng {"id": md5 12 ký tự của chữ gốc, "vi": bản dịch}  — đi git như danh mục; ghi nối đuôi
tr_names.json          tên thư mục / tiêu đề web nhờ dịch lúc đang xem (/media/tr) — riêng từng máy, không git

    python tr_vi.py [số câu tối đa]     dịch mọi tiêu đề / tag chưa có (server tự gọi sau mỗi lần quét / thêm link)
"""
import hashlib
import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import gweb

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = os.path.join(HERE, 'tr_names.json')
VI = re.compile('[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]', re.I)
KANA, HAN, KO, TH = (re.compile(x) for x in ('[\u3040-\u30ff]', '[\u3400-\u9fff]', '[\uac00-\ud7af]', '[\u0e00-\u0e7f]'))
LATIN = re.compile(r"[A-Za-z]{2,}['’]?[a-z]*[\s,.:;!?-]+(?:.*[\s(])?[A-Za-z]{2,}")  # ≥ 2 từ (mã phim "abc_123" thì bỏ)
_lock = threading.Lock()


def key(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:12]


def lang(text, tag=False):
    """Tiếng của câu cần dịch, '' = khỏi dịch (đã là tiếng Việt / chỉ có mã, số)."""
    if KANA.search(text):
        return 'ja'
    if HAN.search(text):
        return 'zh-CN'
    if KO.search(text):
        return 'ko'
    if TH.search(text):
        return 'th'
    if VI.search(text):
        return ''
    return 'en' if (re.search('[A-Za-z]{3,}', text) if tag else LATIN.search(text)) else ''


def path(media_dir):
    return os.path.join(media_dir, 'vi', 'title.jsonl')


def load(media_dir):
    out = {}
    try:
        with open(path(media_dir), encoding='utf-8') as f:
            for line in f:
                try:
                    d = json.loads(line)
                    out[d['id']] = d['vi']
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return out


def _todo(media_dir, have):
    """[(chữ gốc, tiếng)] chưa dịch — mục mới (cuối file) trước."""
    seen, out = set(have), []
    for kind in ('video', 'img'):
        d = os.path.join(media_dir, kind)
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not n.endswith('.jsonl'):
                continue
            with open(os.path.join(d, n), encoding='utf-8') as f:
                for line in f:
                    try:
                        it = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(it, dict):
                        continue
                    for text, tag in [(it.get('title'), False)] + [(t, True) for t in it.get('tags') or []]:
                        if not isinstance(text, str) or not text.strip():
                            continue
                        k = key(text)
                        if k in seen:
                            continue
                        seen.add(k)
                        lg = lang(text, tag)
                        if lg:
                            out.append((text, lg))
    try:
        with open(os.path.join(os.environ.get('KHO_WEB_DIR') or os.path.dirname(media_dir), 'stories.json'), encoding='utf-8') as f:
            titles = [s['title'] for s in json.load(f)['stories']]
    except (OSError, ValueError, KeyError):
        titles = []
    for t in titles:
        k = key(t)
        if k not in seen and lang(t):
            seen.add(k)
            out.append((t, lang(t)))
    return out[::-1]


def run(media_dir, limit=0, threads=2, log=print):
    todo = _todo(media_dir, load(media_dir))
    if limit:
        todo = todo[:limit]
    if not todo:
        log('Dịch tiêu đề: không có mục mới')
        return 0
    batches = []
    for lg in dict.fromkeys(x[1] for x in todo):   # mỗi lô 1 thứ tiếng: lẫn nhiều tiếng thì Google nhận nhầm
        cur, n = [], 0
        for t in (x[0] for x in todo if x[1] == lg):
            if cur and (len(cur) >= 100 or n + len(t) > 3500):
                batches.append((lg, cur))
                cur, n = [], 0
            cur.append(t)
            n += len(t)
        batches.append((lg, cur))
    os.makedirs(os.path.dirname(path(media_dir)), exist_ok=True)
    done, bad = [0], [0]

    def job(b):
        if bad[0] >= 5:   # Google chặn ⇒ thôi, lần sau dịch tiếp
            return
        try:
            res = gweb.translate(b[1], b[0], 'vi')
        except Exception as e:
            bad[0] += 1
            log(f'[!] dịch tiêu đề lỗi: {e}')
            return
        text = ''.join(json.dumps({'id': key(o), 'vi': v}, ensure_ascii=False) + '\n' for o, v in zip(b[1], res) if v)
        with _lock:
            with open(path(media_dir), 'a', encoding='utf-8', newline='\n') as f:
                f.write(text)
            done[0] += len(res)
            if done[0] // 5000 != (done[0] - len(res)) // 5000:
                log(f'Dịch tiêu đề: {done[0]}/{len(todo)}')
    with ThreadPoolExecutor(threads) as ex:
        list(ex.map(job, batches))
    log(f'Dịch tiêu đề: xong {done[0]}/{len(todo)}')
    return done[0]


_names = None


def names(texts):
    """Dịch các tên web đang hiện, nhớ lại trên máy ⇒ {chữ gốc: tiếng Việt}. Lỗi ⇒ thiếu chữ đó (web tự hỏi lại sau)."""
    global _names
    with _lock:
        if _names is None:
            try:
                with open(NAMES, encoding='utf-8') as f:
                    _names = json.load(f)
            except (OSError, ValueError):
                _names = {}
        out = {t: _names[t] for t in texts if t in _names}
    groups = {}
    for t in dict.fromkeys(texts):
        if t not in out:
            groups.setdefault(lang(t, True) or 'auto', []).append(t)
    new = {}

    def job(g):
        try:
            return gweb.translate(g[1], g[0], 'vi')
        except Exception as e:
            print(f'[tr] dịch tên lỗi: {e}')
            return None
    with ThreadPoolExecutor(4) as ex:   # mỗi thứ tiếng 1 lần gọi, chạy song song (2026-12-26)
        done = list(ex.map(job, groups.items()))
    for (lg, ts), res in zip(groups.items(), done):
        if res is None:
            continue
        new.update((t, v) for t, v in zip(ts, res) if v)
        # tên Trung mượn chữ の ("卖茶叶の妈妈") bị coi là tiếng Nhật ⇒ còn nguyên chữ Hán ⇒ dịch lại như tiếng Trung
        for t in ts if lg == 'ja' else ():
            if HAN.search(new.get(t, '')) and not VI.search(new[t]):
                try:
                    new[t] = gweb.translate([t.replace('の', '的')], 'zh-CN', 'vi')[0] or new[t]
                except Exception:
                    new.pop(t)
    if new:
        with _lock:
            _names.update(new)
            with open(NAMES + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(_names, f, ensure_ascii=False)
            os.replace(NAMES + '.tmp', NAMES)
    return {**out, **new}


_alts = {}


def alts(q):
    """Câu tìm tiếng Việt ⇒ [Trung, Nhật, Hàn, Anh] để so thẳng với tên gốc (bản dịch tiêu đề có thể dùng từ khác)."""
    q = ' '.join(q.lower().split())[:100]
    if q not in _alts:
        with ThreadPoolExecutor(5) as ex:
            r = list(ex.map(lambda tl: gweb.translate([q], 'vi', tl)[0], ('zh-CN', 'zh-TW', 'ja', 'ko', 'en')))
        if len(_alts) > 500:
            _alts.clear()
        _alts[q] = list(dict.fromkeys(x for x in r if x and x.lower() != q))
    return _alts[q]


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    import media_proxy
    run(media_proxy.MEDIA_DIR, int(sys.argv[1]) if len(sys.argv) > 1 else 0, int(os.environ.get('TR_THREADS') or 2))
