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


# ---------------------------------------------------------------- dịch phụ đề theo ngữ cảnh (2026-12-16)
# Dịch rời từng câu phụ đề ⇒ câu cụt, xưng hô nhảy loạn ("anh Huo" / "TÔI," / "trung thành với bạn"). Gửi cả đoạn thoại trong
# 1 lần, mỗi câu bọc <a i=N> (như Chrome dịch trang có link) ⇒ Google dịch theo mạch cả đoạn mà vẫn trả đúng từng câu.
# Nối bằng <br> / <p> thì Google vẫn dịch rời; nối bằng xuống dòng thì mất ranh giới câu (đo 2026-12-16).
_A = re.compile(r'<a i="?(\d+)"?>(.*?)</a>', re.S)
# Họ Trung ⇒ âm Hán Việt: câu gốc có họ này mà bản dịch để phiên âm ("ông Huo") ⇒ đổi ("ông Hoắc")
_HO = {'霍': ('Huo', 'Hoắc'), '吴': ('Wu', 'Ngô'), '吳': ('Wu', 'Ngô'), '王': ('Wang', 'Vương'), '李': ('Li', 'Lý'), '张': ('Zhang', 'Trương'),
       '張': ('Zhang', 'Trương'), '刘': ('Liu', 'Lưu'), '劉': ('Liu', 'Lưu'), '陈': ('Chen', 'Trần'), '陳': ('Chen', 'Trần'),
       '杨': ('Yang', 'Dương'), '楊': ('Yang', 'Dương'), '赵': ('Zhao', 'Triệu'), '趙': ('Zhao', 'Triệu'), '黄': ('Huang', 'Hoàng'),
       '黃': ('Huang', 'Hoàng'), '周': ('Zhou', 'Chu'), '徐': ('Xu', 'Từ'), '孙': ('Sun', 'Tôn'), '孫': ('Sun', 'Tôn'), '朱': ('Zhu', 'Chu'),
       '高': ('Gao', 'Cao'), '林': ('Lin', 'Lâm'), '郭': ('Guo', 'Quách'), '罗': ('Luo', 'La'), '羅': ('Luo', 'La'), '宋': ('Song', 'Tống'),
       '谢': ('Xie', 'Tạ'), '謝': ('Xie', 'Tạ'), '韩': ('Han', 'Hàn'), '韓': ('Han', 'Hàn'), '唐': ('Tang', 'Đường'), '沈': ('Shen', 'Thẩm'),
       '许': ('Xu', 'Hứa'), '許': ('Xu', 'Hứa'), '顾': ('Gu', 'Cố'), '顧': ('Gu', 'Cố'), '傅': ('Fu', 'Phó'), '陆': ('Lu', 'Lục'),
       '陸': ('Lu', 'Lục'), '秦': ('Qin', 'Tần'), '江': ('Jiang', 'Giang'), '蒋': ('Jiang', 'Tưởng'), '蔣': ('Jiang', 'Tưởng'),
       '苏': ('Su', 'Tô'), '蘇': ('Su', 'Tô'), '叶': ('Ye', 'Diệp'), '葉': ('Ye', 'Diệp'), '萧': ('Xiao', 'Tiêu'), '蕭': ('Xiao', 'Tiêu')}
_HO_SAU = '先生|小姐|太太|夫人|总|總|少|爷|爺|老师|老師|哥|姐|叔|董|家'   # họ đứng trước các chữ này mới chắc là HỌ


def fix_names(src, vi):
    for han, (py, hv) in _HO.items():
        if py in vi and re.search(f'{han}(?:{_HO_SAU})', src):
            # chỉ khi đứng 1 mình (sau là chữ hoa = tên đầy đủ "Huo Yan" ⇒ để nguyên, khỏi lai nửa Hán Việt nửa phiên âm)
            vi = re.sub(rf'\b{py}\b(?!\s+[A-ZĐ])', hv, vi)
    return re.sub(r'\bBrother (?=[A-ZĐ])', 'anh ', vi)


def translate_ctx(items, sl, prev=()):
    """Dịch các câu liền nhau theo ngữ cảnh. prev: vài câu TRƯỚC đó (chỉ để lấy mạch, không trả về). Trả list cùng độ dài items."""
    if not items:
        return []
    al = list(prev) + list(items)
    # dấu < > & trong câu ⇒ bỏ hẳn (phụ đề không cần), khỏi lẫn với thẻ
    doc = ''.join(f'<a i={i}>{re.sub(r"[<>&]", " ", x)}</a>' for i, x in enumerate(al))
    got = {}
    try:
        r = _s.post(URL, timeout=20, data=json_dumps([[[doc], sl, 'vi'], 'te_lib']).encode('utf-8'),
                    headers={'Content-Type': 'application/json+protobuf', 'X-Goog-API-Key': KEY})
        r.raise_for_status()
        for i, t in _A.findall(r.json()[0][0]):   # câu bị Google xé làm 2 thẻ cùng số ⇒ nối lại
            got[int(i)] = (got.get(int(i), '') + ' ' + re.sub(r'<[^>]+>', '', t)).strip()
    except Exception as e:
        print(f'[gweb] dịch theo ngữ cảnh lỗi ({e}) ⇒ dịch rời từng câu')
    out = [re.sub(r'\s+', ' ', html.unescape(got.get(len(prev) + k, ''))).strip() for k in range(len(items))]
    out = [re.sub(r'^[.,;:!?]\s+', '', v) for v in out]   # dấu câu của câu trước lọt sang đầu câu này
    miss = [k for k, v in enumerate(out) if not re.search(r'\w', v)]
    if miss:   # câu mất chữ (Google dồn sang câu bên) ⇒ dịch rời câu đó
        for k, v in zip(miss, translate([items[k] for k in miss], sl)):
            out[k] = v
    return [fix_names(s, v) for s, v in zip(items, out)]


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    t = time.time()
    print(translate(['我对您是绝对的忠诚。', '霍先生，', '别杀我东西呢，'], 'zh-CN'), round(time.time() - t, 2))
