# -*- coding: utf-8 -*-
"""
Google Dịch cổng "web" (2026-12-12) — cổng mà nút "Dịch trang này" của Chrome dùng (translate-pa, khoá công khai te_lib,
giống userscript _sub SubViet / _dịch). Hạn mức riêng, rộng hơn hẳn cổng gtx (translate_a/single): gtx bị chặn 429 mà
cổng này vẫn chạy. Gửi MẢNG câu ⇒ trả đúng từng câu (không phải tách dòng như gtx). Hỏng ⇒ tự quay về gtx.
"""
import html
import re
import time

import requests

KEY = 'AIzaSyATBXajvzQLTDHEQbcpq0Ihe0vWDHmO520'
URL = 'https://translate-pa.googleapis.com/v1/translateHtml'
_s = requests.Session()


def _web(items, sl, tl):
    r = _s.post(URL, timeout=20, data=json_dumps([[[html.escape(x, quote=False) for x in items], sl, tl], 'te_lib']).encode('utf-8'),
                headers={'Content-Type': 'application/json+protobuf', 'X-Goog-API-Key': KEY})
    r.raise_for_status()
    out = r.json()[0]
    if not isinstance(out, list) or len(out) != len(items):
        raise ValueError('số câu trả về lệch')
    return [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', str(x or '')))).strip() for x in out]


def _gtx(text, sl, tl):
    r = _s.get('https://translate.googleapis.com/translate_a/single', timeout=15,
               params={'client': 'gtx', 'sl': sl, 'tl': tl, 'dt': 't', 'q': text})
    r.raise_for_status()
    return ''.join(s[0] for s in r.json()[0] if s and s[0]).strip()


def json_dumps(o):
    import json
    return json.dumps(o, ensure_ascii=False)


def translate(items, sl='auto', tl='vi', chunk=4000):
    """Danh sách câu ⇒ danh sách bản dịch (cùng độ dài). Cổng web theo lô ≤ chunk ký tự; lỗi ⇒ thử lại rồi gtx từng câu."""
    out, i = [], 0
    while i < len(items):
        j, n = i, 0
        while j < len(items) and (j == i or n + len(items[j]) < chunk):
            n += len(items[j]) + 1
            j += 1
        part = items[i:j]
        res = None
        for k in range(3):
            try:
                res = _web(part, sl, tl)
                break
            except Exception as e:
                err = e
                time.sleep(1.5 * (k + 1))
        if res is None:
            print(f'[gweb] cổng web lỗi ({err}) ⇒ dùng gtx')
            res = [_gtx(x, sl, tl) if x.strip() else '' for x in part]
        out += res
        i = j
    return out


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    t = time.time()
    print(translate(['我对您是绝对的忠诚。', '霍先生，', '别杀我东西呢，'], 'zh-CN'), round(time.time() - t, 2))
