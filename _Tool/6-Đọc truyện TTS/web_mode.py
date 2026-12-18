# -*- coding: utf-8 -*-
"""
Mode Web của Kho Truyện (2026-12-08) — port chế độ Web của Local Cinema (server.js) sang Python, gắn vào story_server.py.

Dán link chương / trang truyện ⇒ server tải HTML, lấy ảnh truyện + danh sách chương + chương trước / sau ⇒ web mở trình đọc
ảnh (ireader.js). Lướt web trong app: khung iframe cách ly đi qua /media/px (server tải hộ trang, chèn script giữ link).
Khác Local Cinema: server chạy trên điện thoại (Termux) / PC bằng Python, KHÔNG có Chromium ẩn ⇒ chỉ đọc được trang có
sẵn ảnh trong HTML (đa số trang truyện tiếng Việt); trang dựng ảnh bằng JavaScript / bị Cloudflare chặn thì báo lỗi.
Dịch ảnh: Google Lens trên server (lens_mode.py, /media/lens) — server chưa cài / Lens lỗi ⇒ imt.js dùng Tesseract trên trình duyệt.

    GET /media/web/open?u=<link>[&refresh=1]   ⇒ mở 1 trang chương (lưu vào danh sách) ⇒ thông tin chương
    GET /media/web/chapter/<id>                ⇒ thông tin chương (danh sách chương dài nhất của cả truyện)
    GET /media/web/list                        ⇒ chương đã mở, mới nhất trước (không kèm danh sách ảnh)
    GET /media/web/del?ids=a,b | ?all=1        ⇒ xoá chương khỏi danh sách
    GET /media/web/check[?run=1]               ⇒ trạng thái kiểm tra chương mới + tổng số chương mới (run=1: kiểm tra ngay)
    GET /media/web/img/<id>/<i>                ⇒ ảnh trang i (tải hộ kèm Referer = trang chương)
    GET /media/web/cover/<id>                  ⇒ ảnh bìa truyện (og:image, không có ⇒ trang thứ 3)
    GET /media/web/pxtoken                     ⇒ {t}: mã cho khung lướt web
    GET /media/px?t=<mã>&u=<link>              ⇒ trang web đã chèn script (khung lướt)
    GET /media/pxa?t=<mã>&r=<trang>&u=<file>   ⇒ ảnh / CSS bị chặn hotlink, tải hộ kèm Referer
Qua tunnel (cổng công khai) /media/px + /media/pxa dùng mã t (HMAC của mã khoá) thay cho ?k=: khung cách ly chạy script
của trang lạ, đưa mã khoá chính vào đó là lộ cho trang lạ dùng ké proxy / xem danh mục.
"""
import gzip
import hashlib
import hmac
import html as htmlmod
import json
import os
import re
import threading
import time
from urllib.parse import urljoin, urlparse, quote

import requests

import media_proxy

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get('KHO_DATA_DIR') or os.path.join(HERE, 'web_data')
WEB_FILE = os.path.join(DATA_DIR, 'web-chapters.json')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'
PX_KEY = ''  # story_server gắn mã khoá tunnel ⇒ mã t của khung lướt

_lock = threading.RLock()
_chapters = {}  # id ⇒ chương (dict), giữ thứ tự thêm
_dirty = False


# ---------------------------------------------------------------- lưu / nạp danh sách chương
def _load():
    try:
        with open(WEB_FILE, encoding='utf-8') as f:
            for c in json.load(f):
                _chapters[c['id']] = c
    except (OSError, ValueError, KeyError):
        pass


def _save_loop():
    global _dirty
    while True:
        time.sleep(2)
        if not _dirty:
            continue
        with _lock:
            _dirty = False
            data = json.dumps(list(_chapters.values()), ensure_ascii=False)
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = WEB_FILE + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(data)
            # Windows: file đích bị diệt virus / editor mở thoáng qua ⇒ os.replace báo PermissionError ⇒ thử lại rồi ghi thẳng
            for _ in range(20):
                try:
                    os.replace(tmp, WEB_FILE)
                    break
                except PermissionError:
                    time.sleep(0.25)
            else:
                with open(WEB_FILE, 'w', encoding='utf-8') as f:
                    f.write(data)
        except OSError as e:
            print(f'[web] Không lưu được danh sách chương: {e}')


def _mark():
    global _dirty
    _dirty = True


def id_of(url):
    return 'w' + hashlib.sha1(('w:' + url).encode('utf-8')).hexdigest()[:12]


def px_token():
    return hmac.new((PX_KEY or 'kho').encode(), b'px', hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- đọc HTML tĩnh: ảnh truyện, danh sách chương, trước / sau
_tls = threading.local()


def _sess():
    s = getattr(_tls, 's', None)
    if s is None:
        s = _tls.s = requests.Session()
    return s


class _CurlResp:
    def __init__(self, content, status, headers, url):
        self.content, self.status_code, self.headers, self.url = content, status, headers, url
        self.ok = 200 <= status < 400


def _get_html(u, headers, timeout):
    """requests bị Cloudflare nhận vân tay TLS ("Just a moment", vd niacg.com) dù trình duyệt / curl vào được ⇒ thử lại
    bằng curl_cffi (giả TLS Chrome); không có (Termux) ⇒ gọi lệnh curl. curl Termux (OpenSSL) mặc định TLS 1.3 vẫn bị 403,
    thêm --tls-max 1.2 thì qua (requests ép TLS 1.2 vẫn bị chặn)."""
    r = _sess().get(u, headers=headers, timeout=timeout, allow_redirects=True)
    if r.headers.get('cf-mitigated') != 'challenge':
        return r
    try:
        from curl_cffi import requests as creq
        r2 = creq.get(u, headers=headers, timeout=timeout[1], allow_redirects=True, impersonate='chrome')
        if r2.headers.get('cf-mitigated') != 'challenge':
            return r2
    except Exception:
        pass
    import subprocess, tempfile
    try:
        with tempfile.TemporaryDirectory() as td:
            hf = os.path.join(td, 'h')
            args = ['curl', '-sL', '--compressed', '--tls-max', '1.2', '-m', str(timeout[1]), '-D', hf, '-w', '\n%{url_effective}']
            for k, v in headers.items():
                args += ['-H', f'{k}: {v}']
            out = subprocess.run(args + [u], capture_output=True, timeout=timeout[1] + 5,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
            raw = open(hf, 'rb').read().decode('latin-1')
        body, _, real = out.rpartition(b'\n')
        last = re.split(r'\r?\n\r?\n(?=HTTP/)', raw.strip())[-1].splitlines()
        hdr = requests.structures.CaseInsensitiveDict(
            (k.strip(), v.strip()) for k, _, v in (ln.partition(':') for ln in last[1:]) if v)
        r3 = _CurlResp(body, int(last[0].split()[1]), hdr, real.decode() or u)
        if r3.headers.get('cf-mitigated') != 'challenge':
            return r3
    except Exception:
        pass
    return r


def _decode(r):
    buf = r.content
    ct = r.headers.get('Content-Type') or ''
    m = re.search(r'charset=([\w-]+)', ct, re.I) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', buf[:4096], re.I)
    cs = m.group(1) if m else 'utf-8'
    if isinstance(cs, bytes):
        cs = cs.decode('ascii', 'ignore')
    try:
        return buf.decode(cs, 'replace')
    except LookupError:
        return buf.decode('utf-8', 'replace')


def fetch_html(u):
    if not media_proxy._public_host(u):
        raise ValueError('Link không hợp lệ')
    r = _get_html(u, {'User-Agent': UA, 'Accept': 'text/html,*/*;q=0.8', 'Accept-Language': 'vi,en;q=0.8'}, (10, 25))
    if r.headers.get('cf-mitigated') == 'challenge':
        raise ValueError('Trang bắt kiểm tra Cloudflare (cần trình duyệt thật)')
    if not r.ok:
        raise ValueError(f'Trang trả lỗi HTTP {r.status_code}')
    return _decode(r), r.url or u


_CHAP_RE = re.compile(r'(?:chap(?:ter)?|chương|chuong|episode|ep|tập|tap|cap[ií]tulo|chapitre|kapitel|глава|bölüm|ตอนที่|ตอน'
                      r')[\s._-]*(\d+(?:\.\d+)?)|(?<![^\W\d_])(?:ch|cap)(?:\.\s*|\s+)(\d+(?:\.\d+)?)', re.I)
# Trang Trung / Nhật / Hàn: "第01话", "第十二話", "3話", "12화" (vd 91jmd.com: link chương là chuỗi ngẫu nhiên, số chỉ nằm trong chữ)
_CJK_RE = re.compile(r'第\s*(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千]+)\s*[话話章回集卷]|(\d+(?:\.\d+)?)\s*[话話화]')
_CN_D = {c: i for i, c in enumerate('零一二三四五六七八九')} | {'〇': 0, '两': 2}


def _cn_num(t):
    if re.fullmatch(r'\d+(?:\.\d+)?', t):
        return float(t)
    total, cur = 0, 0
    for ch in t:
        if ch in _CN_D:
            cur = _CN_D[ch]
        else:
            total += (cur or 1) * {'十': 10, '百': 100, '千': 1000}[ch]
            cur = 0
    return float(total + cur)


def chap_num(s):
    m = _CHAP_RE.search(s or '')
    if m:
        return float(m.group(1) or m.group(2))
    m = _CJK_RE.search(s or '')
    return _cn_num(m.group(1) or m.group(2)) if m else None


def cur_num(p, real):
    """Số chương của trang đang mở: trong link; không có ⇒ theo link này trong danh sách chương; link chỉ là số
    (".../35" mà danh sách là ".../chapter-35", manga18.club) ⇒ số đó nếu khớp đúng 1 chương."""
    k = url_key(real)
    n = chap_num(k)
    if n is None:
        n = next((x['n'] for x in p['chapters'] if x['u'] == k), None)
    if n is None:
        m = re.search(r'/(\d+(?:\.\d+)?)(?:\.html?)?$', k)
        if m and sum(x['n'] == float(m.group(1)) for x in p['chapters']) == 1:
            n = float(m.group(1))
    return n


def url_key(u):
    return re.sub(r'/$', '', re.sub(r'[?#].*$', '', str(u or '')))


def _strip(s):
    return re.sub(r'\s+', ' ', htmlmod.unescape(re.sub(r'<[^>]+>', ' ', str(s or '')))).strip()


def _origin(u):
    p = urlparse(u)
    return f'{p.scheme}://{p.netloc}'


_NEXT_RE = re.compile(r'\bnext\b|chương sau|chap sau|chương tiếp|下一[章话話页頁]|다음\s*화|次の話|siguiente|suivant', re.I)
_PREV_RE = re.compile(r'\bprev(ious)?\b|chương trước|chap trước|上一[章话話页頁]|이전\s*화|前の話|anterior|précédent', re.I)


def parse_static_page(html, base):
    def absu(u):
        try:
            return urljoin(base, htmlmod.unescape(u))
        except ValueError:
            return None

    m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.I | re.S)
    title = _strip(m.group(1)) if m else ''
    if not title:
        m = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
        title = _strip(m.group(1)) if m else ''
    # Ảnh bìa truyện: og:image (trang chương thường gắn bìa của bộ)
    cover = None
    og = re.search(r'<meta\b[^>]*(?:property|name)\s*=\s*["\']og:image["\'][^>]*>', html, re.I)
    if og:
        cm = re.search(r'\scontent\s*=\s*["\']([^"\']+)', og.group(0), re.I)
        cover = absu(cm.group(1)) if cm else None
    # Ảnh: link thật của ảnh lazy-load ⇒ gom theo thư mục, nhóm đông nhất (≥ 3) = ảnh trang truyện (bỏ logo / quảng cáo)
    # Thẻ đánh dấu là trang truyện (data-page, id="page_3", class comic_img...) được ưu tiên: chương ngắn (niacg 6 ảnh)
    # thì thư mục icon danh mục (8 ảnh) đông hơn ⇒ chọn nhầm icon
    imgs, marked = [], []
    for tag in re.findall(r'<img\b[^>]*>', html, re.I):
        def at(n):
            mm = re.search(r'\s' + n + r'\s*=\s*["\']([^"\']+)', tag, re.I)
            return mm.group(1) if mm else None
        raw = at('data-original') or at('data-src') or at('data-lazy-src') or at('data-cdn') or at('src') or ''
        u = absu(raw.strip()) if raw else None
        if u and re.match(r'https?:', u) and u not in imgs:
            imgs.append(u)
            if re.search(r'\sdata-page\s*=|\sid\s*=\s*["\']page[_-]?\d|\sclass\s*=\s*["\'][^"\']*(comic|chapter|reader|manga)', tag, re.I):
                marked.append(u)

    def biggest(lst):
        groups = {}
        for u in lst:
            groups.setdefault(re.sub(r'/[^/]*$', '', re.sub(r'[?#].*$', '', u)), []).append(u)
        return max(groups.values(), key=len) if groups else []
    best = biggest(marked)  # thẻ đã đánh dấu: 2 ảnh là đủ; không đánh dấu thì nhóm ≥ 3 (bỏ logo / quảng cáo)
    if len(best) < 2:
        best = biggest(imgs)
        best = best if len(best) >= 3 else []
    pages = best
    # Link chương (cùng trang web, có số chương) + link trang truyện (phần đầu của link chương đang mở)
    origin, here = _origin(base), url_key(base)
    chapters, seen_n, story, nav = [], set(), None, {}
    links = []  # (thuộc tính, link, chữ): thẻ <a> + mục của ô <select> chọn chương có value là link (như exe Local Cinema)
    for am in re.finditer(r'<a\b([^>]*)>(.*?)</a>', html, re.I | re.S):
        hm = re.search(r'\shref\s*=\s*["\']([^"\']+)', am.group(1), re.I)
        if hm and not re.match(r'(javascript:|#)', hm.group(1), re.I):
            links.append((am.group(1), hm.group(1), _strip(am.group(2))))
    for sm in re.finditer(r'<select\b[^>]*>(.*?)</select>', html, re.I | re.S):
        for om in re.finditer(r'<option\b([^>]*)>(.*?)</option>', sm.group(1), re.I | re.S):
            vm = re.search(r'\s(?:value|data-url|data-href)\s*=\s*["\']([^"\']*/[^"\']*)', om.group(1), re.I)
            if vm:
                links.append(('', vm.group(1), _strip(om.group(2))))
    for attrs, href, t in links:
        u = absu(href)
        if not u or not u.startswith(origin):
            continue
        key = url_key(u)
        if len(key) > len(origin) + 1 and key != here and here.startswith(key) and (not story or len(key) > len(story)):
            story = key
        # Nút chương trước / sau: rel="next|prev" hoặc chữ trên nút (dự phòng khi không suy được từ số chương)
        if key != here and attrs:
            lab = t + ' ' + ' '.join(re.findall(r'\s(?:title|aria-label|class)\s*=\s*["\']([^"\']*)', attrs, re.I))
            rel = re.search(r'\srel\s*=\s*["\']([^"\']*)', attrs, re.I)
            rel = rel.group(1).lower().split() if rel else []
            if 'disabled' not in lab.lower():
                for d, rx in (('next', _NEXT_RE), ('prev', _PREV_RE)):
                    if d not in nav and (d in rel or (len(t) <= 40 and rx.search(lab))):
                        nav[d] = key
        n = chap_num(t + ' ' + key)
        if n is None or len(t) > 80 or n in seen_n:
            continue
        seen_n.add(n)
        chapters.append({'t': t or key.rsplit('/', 1)[-1], 'u': key, 'n': n})
    chapters.sort(key=lambda x: -x['n'])  # chương mới nhất trước (như trang truyện)
    return {'title': title, 'pages': pages, 'chapters': chapters, 'story': story, 'nav': nav,
            'cover': cover if cover and re.match(r'https?:', cover) else None}


def static_web_fetch(url):
    html, real = fetch_html(url)
    p, opened = parse_static_page(html, real), None
    # Trang giới thiệu truyện (không có ảnh / link không mang số chương mà có danh sách chương) ⇒ mở chương đọc gần nhất
    # đã lưu, chưa có thì chương nhỏ nhất
    if (not p['pages'] or cur_num(p, real) is None) and len(p['chapters']) >= 2:
        in_list = {x['u'] for x in p['chapters']}
        with _lock:
            saved = sorted((c for c in _chapters.values() if url_key(c['url']) in in_list), key=lambda c: -(c.get('at') or 0))
        pick = url_key(saved[0]['url']) if saved else p['chapters'][-1]['u']
        full = p['chapters']
        html, real = fetch_html(pick)
        p = parse_static_page(html, real)
        if len(full) > len(p['chapters']):
            p['chapters'] = full
        opened = url_key(real)
    elif p['pages'] and p['story'] and len(p['chapters']) < 30:
        # Trang chương thường chỉ có vài link chương ⇒ lấy đủ danh sách ở trang truyện
        try:
            s = parse_static_page(fetch_html(p['story'])[0], p['story'])
            if len(s['chapters']) > len(p['chapters']):
                p['chapters'] = s['chapters']
        except Exception:
            pass
    # Bỏ link chương của truyện KHÁC (khung "mới cập nhật" / "có thể bạn thích"): giữ link cùng đường dẫn truyện
    pre = story_prefix([{'url': real}])
    mine = [x for x in p['chapters'] if x['u'].startswith(pre)] if pre else []
    if len(mine) >= 2:
        p['chapters'] = mine
    cur = cur_num(p, real)
    asc = sorted(x['n'] for x in p['chapters'])
    by_n = {x['n']: x['u'] for x in p['chapters']}
    i = asc.index(cur) if cur in asc else -1
    # Trước / sau: theo số chương; không suy được ⇒ nút "chương trước / sau" trên trang
    prev = by_n[asc[i - 1]] if i > 0 else None if i == 0 else p['nav'].get('prev')
    nxt = by_n[asc[i + 1]] if 0 <= i < len(asc) - 1 else None if i >= 0 else p['nav'].get('next')
    return {
        'title': p['title'], 'url': real, 'pages': p['pages'], 'opened': opened, 'cover': p['cover'],
        'chapters': [{'t': x['t'], 'u': x['u']} for x in p['chapters']],
        'prev': prev, 'next': nxt,
    }


# Tên chương gọn: chữ link chương hay dính rác (nút "▶ Continue Reading Chapter 83", ngày đăng, tên truyện + nhóm dịch)
_TITLE_RE = re.compile(r'(?:^|[\W\d_])((?:chap(?:ter)?|chương|chuong|ch\.|episode|ep|tập|tap)\s*\d+(?:\.\d+)?)', re.I)
_BTN_RE = re.compile(r'^(chap(ter)?|chuong|chương)-\d|continue|\bread|đọc|prev|next|trước|sau|first|last|mới nhất|start', re.I)


def chap_title(t, u):
    t = re.sub(r'\s+', ' ', re.sub(r'\s*">.*$', '', str(t or ''))).strip()
    m = _TITLE_RE.search(t)
    if m:
        return m.group(1)[:80]
    if re.fullmatch(r'\d+(?:\.\d+)?', t):
        return 'Chapter ' + t
    n = chap_num(url_key(u))
    if n is not None and (not t or _BTN_RE.search(t)):
        return 'Chapter ' + (str(int(n)) if n == int(n) else str(n))
    return t[:80]


def clean_chapters(arr):
    if not isinstance(arr, list):
        return []
    out = [x for x in arr if isinstance(x, dict) and isinstance(x.get('u'), str) and re.match(r'https?:', x['u'])]
    return [{'t': chap_title(x.get('t'), x['u']), 'u': x['u']} for x in out[:3000]]


def own_chapters(url, arr):
    """Bỏ link chương của truyện KHÁC (cột "mới cập nhật" trên trang truyện) — giữ link cùng đường dẫn truyện với chương
    `url`. Lỗi thật 2026-12-18 (hentai18.net): check_new lưu cả cột bên ⇒ 9 truyện khác nhau dính chung 1 link ⇒ gom làm 1,
    đường dẫn chung tụt còn "/read-hentai/". Không nhận ra đường dẫn / ít hơn 2 link khớp ⇒ giữ nguyên."""
    if not isinstance(arr, list):
        return arr
    pre = story_prefix([{'url': url}])
    mine = [x for x in arr if url_key(x['u']).startswith(pre)] if pre else []
    return mine if len(mine) >= 2 else arr


def borrow_chapters(c):
    """Chương thiếu danh sách ⇒ mượn của chương khác đã lưu mà danh sách có chứa chương này (cùng bộ)."""
    me = url_key(c['url'])
    for o in _chapters.values():
        if o is not c and isinstance(o.get('chapters'), list) and any(url_key(x['u']) == me for x in o['chapters']):
            c['chapters'] = o['chapters']
            _mark()
            return


# ---------------------------------------------------------------- tự kiểm tra chương mới (mỗi truyện ≤ 1 lần / 6 giờ)
CHECK_EVERY = 6 * 3600
_check = {'running': False, 'at': 0, 'done': 0, 'total': 0}


def story_groups():
    par, owner = {}, {}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    for cid in _chapters:
        par[cid] = cid
    for c in _chapters.values():
        for u in [c['url']] + [x['u'] for x in own_chapters(c['url'], c.get('chapters') or [])]:
            k = url_key(u)
            if k not in owner:
                owner[k] = c['id']
            else:
                a, b = find(c['id']), find(owner[k])
                if a != b:
                    par[a] = b
    g = {}
    for c in _chapters.values():
        g.setdefault(find(c['id']), []).append(c)
    return list(g.values())


def new_of(g):
    saved, seen, out = {url_key(c['url']) for c in g}, set(), []
    for c in g:
        for x in (c.get('upd') or {}).get('list') or []:
            k = url_key(x['u'])
            if k not in saved and k not in seen:
                seen.add(k)
                out.append(x)
    return out


_PRE_A = re.compile(r'(?:chap(?:ter)?|chương|chuong|episode|tập|tap)[\s._-]*(\d+(?:\.\d+)?)', re.I)
_PRE_B = re.compile(r'(?:ep|ch)[\s._-]*(\d+(?:\.\d+)?)', re.I)


def story_prefix(g):
    """Đường dẫn chung của truyện từ link các chương đã đọc: cắt tại số chương; không cắt được ⇒ None."""
    def cut(u):
        k = url_key(u)
        ms = list(_PRE_A.finditer(k)) or list(_PRE_B.finditer(k))
        if not ms:
            # Link chương không mang số (".../manga/51222/VSFWdGFL...") ⇒ thư mục cha, cần ≥ 2 đoạn để không quá chung
            par = k.rsplit('/', 1)[0]
            return par + '/' if urlparse(par).path.count('/') >= 2 else None
        m = ms[-1]
        return k[:m.start()] if m.start() > 0 and k[m.start() - 1] == '/' else k[:m.start(1)]
    ps = [p for p in (cut(c['url']) for c in g) if p]
    if not ps:
        return None
    p = ps[0]
    for x in ps:
        i = 0
        while i < len(p) and i < len(x) and p[i] == x[i]:
            i += 1
        p = p[:i]
    return p if len(p) > len(_origin(g[0]['url'])) + 3 else None


def page_chapters(u):
    try:
        p = parse_static_page(*fetch_html(u))
    except Exception:
        return []
    if p['story'] and len(p['chapters']) < 30:
        try:
            s = parse_static_page(fetch_html(p['story'])[0], p['story'])
            if len(s['chapters']) > len(p['chapters']):
                p['chapters'] = s['chapters']
        except Exception:
            pass
    return p['chapters']


def check_new(force=False):
    global _check
    with _lock:
        if _check['running']:
            return
        groups = story_groups()
        _check = {'running': True, 'at': time.time(), 'done': 0, 'total': len(groups)}
    try:
        for g in groups:
            head = max(g, key=lambda c: c.get('at') or 0)
            if not force and time.time() - (head.get('chk') or 0) < CHECK_EVERY:
                _check['done'] += 1
                continue
            fresh = page_chapters(head['url'])
            with _lock:
                head['chk'] = time.time()
                _mark()
                if fresh:
                    known_lists = [x for c in g for x in [{'t': c['title'], 'u': c['url']}] + (c.get('chapters') or [])]
                    known = {url_key(x['u']) for x in known_lists}
                    pre = story_prefix(g)
                    same = lambda u: not pre or url_key(u).startswith(pre)
                    nums = [n for n in (chap_num(x['t'] + ' ' + x['u']) for x in known_lists if same(x['u'])) if n is not None]
                    max_n = max(nums) if nums else None
                    # Chương mới = chưa biết + cùng đường dẫn truyện + số lớn hơn mọi chương đã biết
                    add = [{'t': chap_title(x['t'], x['u']), 'u': x['u']} for x in fresh
                           if pre and same(x['u']) and url_key(x['u']) not in known and max_n is not None and x['n'] > max_n]
                    if add:
                        old = [o for o in (head.get('upd') or {}).get('list') or [] if all(url_key(a['u']) != url_key(o['u']) for a in add)]
                        head['upd'] = {'at': time.time(), 'list': (add + old)[:200]}
                        print(f'[web] {head["host"]}: {len(add)} chương mới — {add[0]["t"]}')
                    clean = own_chapters(head['url'], clean_chapters([{'t': x['t'], 'u': x['u']} for x in fresh]))
                    if len(clean) >= len(head.get('chapters') or []):
                        head['chapters'] = clean
            _check['done'] += 1
            time.sleep(3)  # giãn cách, không dồn request vào 1 trang web
    finally:
        _check['running'] = False


def _check_loop():
    time.sleep(180)  # khởi động 3 phút rồi kiểm tra lần đầu
    while True:
        try:
            check_new()
        except Exception as e:
            print(f'[web] kiểm tra chương mới lỗi: {e}')
        time.sleep(1800)  # mỗi 30 phút xem truyện nào đã quá 6 giờ chưa kiểm tra


def new_total():
    with _lock:
        return sum(len(new_of(g)) for g in story_groups())


def start():
    _load()
    # Dữ liệu cũ ⇒ làm sạch tên chương 1 lần
    for c in _chapters.values():
        if isinstance(c.get('chapters'), list):
            c['chapters'] = own_chapters(c['url'], clean_chapters(c['chapters']))
        up, pre = c.get('upd'), story_prefix([c])
        if pre and isinstance(up, dict) and up.get('list'):  # "chương mới" tính lúc còn gộp nhầm ⇒ bỏ chương truyện khác
            up['list'] = [x for x in up['list'] if url_key(x['u']).startswith(pre)]
    threading.Thread(target=_save_loop, daemon=True).start()
    threading.Thread(target=_check_loop, daemon=True).start()


# ---------------------------------------------------------------- khung lướt web /media/px
_px_cache = {}  # link ⇒ (html, real, lúc) — trang vừa xem (3 phút, 40 trang) ⇒ Back hiện ngay

# Script chèn đầu trang: mọi link / form đi tiếp qua /media/px, báo link hiện tại cho app (postMessage), ảnh / CSS lỗi
# (CDN chặn hotlink vì khung không gửi Referer) ⇒ đổi sang /media/pxa. Gốc server lấy từ chính địa chỉ khung (máy / tunnel).
PX_INJECT = '''<script>(function(){
var B=location.href.replace(/\\/media\\/px\\?.*$/,''),T=%(t)s,REAL=%(real)s;
var PX=B+'/media/px?t='+T+'&u=',PXA=B+'/media/pxa?t='+T+'&r='+encodeURIComponent(REAL)+'&u=';
function abs(h){try{return new URL(h,REAL).href}catch(e){return null}}
addEventListener('error',function(e){var el=e.target,u;if(!el||!el.tagName||el.dataset.lcpxa)return;
if(el.tagName==='IMG')u=abs(el.currentSrc||el.getAttribute('src'));else if(el.tagName==='LINK'&&/stylesheet/i.test(el.rel))u=abs(el.getAttribute('href'));
if(!u||!/^https?:/i.test(u))return;el.dataset.lcpxa=1;if(el.tagName==='IMG'){el.removeAttribute('srcset');el.src=PXA+encodeURIComponent(u)}else el.href=PXA+encodeURIComponent(u)},true);
function busy(){try{parent.postMessage({lcpx:'loading'},'*')}catch(e){}}
function go(u){if(u&&/^https?:/i.test(u)){busy();location.href=PX+encodeURIComponent(u)}}
function tell(ready){try{parent.postMessage({lcpx:'nav',url:REAL,title:document.title,ready:ready},'*')}catch(e){}}
tell(false);document.addEventListener('DOMContentLoaded',function(){tell(true)});addEventListener('beforeunload',busy);
document.addEventListener('click',function(e){var a=e.target&&e.target.closest&&e.target.closest('a[href]');if(!a||e.defaultPrevented)return;var h=a.getAttribute('href');if(!h||/^(#|javascript:|mailto:|tel:)/i.test(h))return;var u=abs(h);if(!u||!/^https?:/i.test(u))return;e.preventDefault();go(u)},true);
document.addEventListener('submit',function(e){var f=e.target;if((f.getAttribute('method')||'get').toLowerCase()!=='get')return;e.preventDefault();var u=new URL(f.getAttribute('action')||REAL,REAL);new FormData(f).forEach(function(v,k){if(typeof v==='string')u.searchParams.set(k,v)});go(u.href)},true);
window.open=function(u){if(u)go(abs(u));return null};
window.addEventListener('message',function(e){if(e.data&&e.data.lcpx==='back')history.back()});
})();</script>'''


def _page(h, code, msg):
    media_proxy._send(h, code, f'<!doctype html><meta charset="utf-8"><body style="font:15px system-ui;padding:24px;color:#444">{msg}</body>'.encode('utf-8'),
                      'text/html; charset=utf-8', {'Referrer-Policy': 'no-referrer'})


def _px(h, qs):
    u = qs.get('u', [''])[0]
    p = urlparse(u)
    if p.scheme not in ('http', 'https') or not p.hostname:
        return _page(h, 400, 'Link không hợp lệ')
    # Tìm Google: Google bắt bật JavaScript ⇒ không có Chromium thì đổi sang DuckDuckGo bản HTML
    if re.fullmatch(r'www\.google\.[a-z.]+', p.hostname) and p.path == '/search':
        q = (re.search(r'(?:^|&)q=([^&]*)', p.query) or [None, ''])[1]
        return media_proxy._send(h, 302, b'', 'text/plain', {'Location': f'/media/px?t={px_token()}&u=' + quote('https://html.duckduckgo.com/html/?q=' + q, safe='')})
    hit = _px_cache.get(u)
    if hit and time.time() - hit[2] < 180 and not qs.get('fresh'):
        html, real = hit[0], hit[1]
    else:
        if not media_proxy._public_host(u):
            return _page(h, 400, 'Link không hợp lệ')
        try:
            r = _get_html(u, {'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8', 'Accept-Language': 'vi,en;q=0.8'}, (10, 30))
        except requests.RequestException as e:
            return _page(h, 502, 'Không tải được trang: ' + htmlmod.escape(str(e)) + '<br><br>Trang có thể bị nhà mạng chặn — thử bấm “Mở trang gốc”.')
        real = r.url or u
        if r.headers.get('cf-mitigated') == 'challenge':
            return _page(h, 403, 'Trang này bắt kiểm tra Cloudflare (“Just a moment…”) — server không có trình duyệt thật để vượt qua.<br><br>Mở bằng trình duyệt rồi gửi link chương về app.')
        ct = r.headers.get('Content-Type') or ''
        if not re.search(r'html|xml', ct, re.I):  # ảnh, PDF... ⇒ mở thẳng link gốc
            return media_proxy._send(h, 302, b'', 'text/plain', {'Location': real, 'Referrer-Policy': 'no-referrer'})
        html = _decode(r)
        if not r.ok and not html:
            return _page(h, r.status_code, f'Trang trả lỗi HTTP {r.status_code}')
        _px_cache.pop(u, None)
        _px_cache[u] = (html, real, time.time())
        while len(_px_cache) > 40:
            _px_cache.pop(next(iter(_px_cache)))
    head = (f'<base href="{htmlmod.escape(real)}"><meta name="referrer" content="no-referrer">'
            + PX_INJECT % {'t': json.dumps(px_token()), 'real': json.dumps(real)})
    html = re.sub(r'<meta[^>]+http-equiv=["\']?content-security-policy[^>]*>', '', html, flags=re.I)
    m = re.search(r'<head[^>]*>', html, re.I)
    html = html[:m.end()] + head + html[m.end():] if m else head + html
    body = html.encode('utf-8')
    hdr = {'Referrer-Policy': 'no-referrer', 'Cache-Control': 'no-store'}
    # Nén gzip (trang 200KB–1MB ⇒ nhỏ ~5 lần) — qua tunnel / 4G đây là phần tốn thời gian nhất
    if 'gzip' in (h.headers.get('Accept-Encoding') or '') and len(body) > 1024:
        body = gzip.compress(body, 6)
        hdr['Content-Encoding'] = 'gzip'
    media_proxy._send(h, 200, body, 'text/html; charset=utf-8', hdr)


def _pxa(h, qs):
    u, ref = qs.get('u', [''])[0], qs.get('r', [''])[0]
    if not media_proxy._public_host(u):
        return media_proxy._send(h, 400, b'', 'text/plain')
    try:
        r = _sess().get(u, headers={'User-Agent': UA, 'Referer': ref, 'Accept': '*/*'}, timeout=(10, 30), allow_redirects=True)
    except requests.RequestException:
        return media_proxy._send(h, 502, b'', 'text/plain')
    ct = r.headers.get('Content-Type') or 'application/octet-stream'
    buf = r.content
    if re.search(r'text/css', ct, re.I):
        pre = f'/media/pxa?t={px_token()}&r={quote(ref, safe="")}&u='
        base = r.url or u

        def rep(m):
            x = m.group(2)
            if re.match(r'(data:|#)', x, re.I):
                return m.group(0)
            return f'url("{pre}{quote(urljoin(base, x), safe="")}")'
        buf = re.sub(r'url\(\s*([\'"]?)([^\'")]+)\1\s*\)', rep, r.text).encode('utf-8')
    # Lỗi (403 / 404) thì không cho trình duyệt nhớ — nhớ lỗi cả ngày là hỏng trang
    media_proxy._send(h, r.status_code, buf, ct, {'Cache-Control': 'max-age=86400' if r.ok else 'no-store', 'Referrer-Policy': 'no-referrer'})


# ---------------------------------------------------------------- ảnh trang / ảnh bìa
def _img(h, url, ref, cache='max-age=604800'):
    if not url or not media_proxy._public_host(url):
        return media_proxy._send(h, 404, b'', 'text/plain')
    try:
        r = _sess().get(url, headers={'User-Agent': UA, 'Referer': ref, 'Accept': 'image/avif,image/webp,image/*,*/*;q=0.8'},
                        timeout=(10, 60), allow_redirects=True)
    except requests.RequestException as e:
        return media_proxy._send(h, 502, f'Không tải được ảnh: {e}'.encode('utf-8'), 'text/plain; charset=utf-8')
    if not r.ok:
        return media_proxy._send(h, 502, f'Ảnh trả lỗi HTTP {r.status_code}'.encode('utf-8'), 'text/plain; charset=utf-8')
    ct = r.headers.get('Content-Type') or 'image/jpeg'
    if not ct.startswith('image/'):
        return media_proxy._send(h, 502, b'not image', 'text/plain')
    media_proxy._send(h, 200, r.content, ct, {'Cache-Control': cache})


def _cover(h, c):
    # Ảnh bìa = og:image của trang; chương lưu từ trước chưa có ⇒ đọc lại HTML 1 lần (lỗi ⇒ cover '' không thử lại).
    # Không có ⇒ trang thứ 3 của chương (1–2 trang đầu hay là banner quảng cáo / credit)
    if 'cover' not in c:
        try:
            c['cover'] = parse_static_page(*fetch_html(c['url']))['cover'] or ''
        except Exception:
            c['cover'] = ''
        _mark()
    pages = c.get('pages') or []
    url = c.get('cover') or (pages[min(2, len(pages) - 1)] if pages else '')
    _img(h, url, c['url'])


# ---------------------------------------------------------------- xử lý request
def _json(h, data, status=200):
    media_proxy._json(h, data, status)


def handle(h, path, qs):
    """Trả True nếu là request của mode Web (đã trả lời)."""
    if path == '/media/px':
        _px(h, qs)
        return True
    if path == '/media/pxa':
        _pxa(h, qs)
        return True
    if not path.startswith('/media/web/'):
        return False
    if path == '/media/web/pxtoken':
        _json(h, {'t': px_token()})
    elif path == '/media/web/open':
        _open(h, qs)
    elif path == '/media/web/list':
        with _lock:
            out = sorted(({k: v for k, v in c.items() if k != 'pages'} for c in _chapters.values()), key=lambda c: -(c.get('at') or 0))
            # Đường dẫn truyện (web.js webSeriesKey: yêu thích theo cả bộ khi link chương không nhận ra được tên truyện)
            pre = {c['id']: story_prefix(g) for g in story_groups() for c in g}
            for c in out:
                c['story'] = pre.get(c['id'])
        _json(h, out)
    elif path == '/media/web/del':
        with _lock:
            ids = list(_chapters) if qs.get('all') else qs.get('ids', [''])[0].split(',')
            for i in ids:
                _chapters.pop(i, None)
            _mark()
        _json(h, {'ok': True})
    elif path == '/media/web/check':
        run = bool(qs.get('run'))
        if run and not _check['running']:
            threading.Thread(target=check_new, args=(True,), daemon=True).start()
        _json(h, dict(_check, running=_check['running'] or run, n=new_total()))
    elif path.startswith('/media/web/chapter/'):
        _chapter(h, path.rsplit('/', 1)[-1])
    elif path.startswith('/media/web/img/'):
        parts = path.split('/')
        c = _chapters.get(parts[-2])
        i = int(parts[-1]) if parts[-1].isdigit() else -1
        if not c or not 0 <= i < len(c['pages']):
            _json(h, {'error': 'Không có ảnh'}, 404)
        else:
            _img(h, c['pages'][i], c['url'])
    elif path.startswith('/media/web/cover/'):
        c = _chapters.get(path.rsplit('/', 1)[-1])
        if not c:
            _json(h, {'error': 'Không có chương'}, 404)
        else:
            _cover(h, c)
    else:
        _json(h, {'error': 'Not found'}, 404)
    return True


def _chapter(h, cid):
    with _lock:
        c = _chapters.get(cid)
        if not c:
            return _json(h, {'error': 'Không tìm thấy chương'}, 404)
        if 'chapters' not in c:
            borrow_chapters(c)
        # Ô chọn chương: danh sách DÀI NHẤT của cả truyện (chỉ phần cùng đường dẫn truyện) + chương mới chưa có
        g = next((x for x in story_groups() if c in x), [c])
        pre = story_prefix(g)
        mine = lambda l: [x for x in l or [] if not pre or url_key(x['u']).startswith(pre)]
        best = c.get('chapters') or []
        for o in g:
            if len(mine(o.get('chapters'))) > len(mine(best)):
                best = o['chapters']
        have = {url_key(x['u']) for x in best}
        add = [x for x in new_of(g) if url_key(x['u']) not in have]
        out = dict(c, chapters=add + list(best), story=pre)
        # Chương lưu lúc chưa nhận ra danh sách (prev / next trống) ⇒ suy từ danh sách (mới nhất trước)
        if not c.get('prev') and not c.get('next'):
            keys = [url_key(x['u']) for x in out['chapters']]
            me = url_key(c['url'])
            if me in keys:
                i = keys.index(me)
                out['next'] = out['chapters'][i - 1]['u'] if i > 0 else None
                out['prev'] = out['chapters'][i + 1]['u'] if i + 1 < len(keys) else None
    _json(h, out)


def _open(h, qs):
    u = qs.get('u', [''])[0]
    p = urlparse(u)
    if p.scheme not in ('http', 'https') or not p.hostname:
        return _json(h, {'error': 'Link không hợp lệ'}, 400)
    refresh = bool(qs.get('refresh'))
    cid = id_of(u)
    with _lock:
        c = _chapters.get(cid)
    if not c or not c.get('pages') or refresh:
        try:
            r = static_web_fetch(u)
        except Exception as e:
            return _json(h, {'error': f'Không mở được trang: {e}'}, 502)
        if not r['pages']:
            return _json(h, {'error': 'Không tìm thấy ảnh truyện trong trang (trang có thể dựng ảnh bằng JavaScript — '
                                      'server Kho Truyện không có trình duyệt ẩn như Local Cinema). Mở trang gốc để đọc.'}, 422)
        # Link trang truyện ⇒ đã mở 1 chương (opened): lưu theo link chương đó; đã lưu rồi thì dùng lại
        at = r['opened'] or u
        with _lock:
            if r['opened']:
                cid = id_of(at)
                c = _chapters.get(cid)
            chapters = clean_chapters(r['chapters'])
            real = r['url'] if not r['opened'] and re.match(r'https?:', r['url'] or '') else at
            if c and c.get('pages') and not refresh:
                if len(chapters) > len(c.get('chapters') or []):
                    c['chapters'] = chapters
            else:
                c = {'id': cid, 'url': real, 'host': urlparse(real).netloc, 'title': (r['title'] or p.netloc).strip()[:200],
                     'pages': r['pages'], 'count': len(r['pages']), 'next': r['next'], 'prev': r['prev'], 'chapters': chapters}
            if r['cover']:
                c['cover'] = r['cover']
        print(f'[web] mở {at}: {len(r["pages"])} ảnh, {len(chapters)} chương')
    with _lock:
        c['at'] = time.time()
        _chapters.pop(cid, None)
        _chapters[cid] = c
        _mark()
    _json(h, c)
