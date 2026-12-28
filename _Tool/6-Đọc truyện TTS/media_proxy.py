# -*- coding: utf-8 -*-
"""
Mode Video + Hình ảnh của web Kho Truyện (2026-12-07) — phần server, gắn vào story_server.py (cổng 9999).

Drive chết ⇒ không còn file trên máy, chỉ có LINK media do các tool ở zzz/Python/_media_link lấy về:
    <gốc Audio>/Media/video/<nguồn>.jsonl, Media/img/<nguồn>.jsonl, Media/img/<nguồn>/<id>.json
Trang nguồn chặn hot-link (Referer, Origin, cookie) ⇒ web không lấy thẳng được, phải đi qua proxy này:
    GET /media/ping                ⇒ {ok, video: số video, img: số bộ ảnh}   (web dò để hiện / ẩn 2 nút mode)
    GET /media/list?kind=video|img ⇒ mọi mục của các nguồn (gzip + ETag)
    GET /media/album/<id>          ⇒ {files: [...], chaps?: [...]}
    GET /media/resolve/<id>        ⇒ link mới cho video link hết hạn (gọi resolve() của adapter nguồn)
    GET /media/sched[/set?on=a,b&h=3 | /run] ⇒ hẹn giờ quét mục mới mỗi ngày (nguồn đã tích, giờ chạy) / quét ngay
    GET /m?s=<nguồn>&u=<url>       ⇒ lấy url với header của nguồn, chuyển Range; m3u8 ⇒ viết lại mọi link con về /m
"""
import base64
import difflib
import gzip
import hashlib
import importlib.util
import inspect
import io
import ipaddress
import re
import json
import os
import pickle
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urljoin, urlparse, quote

import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # gốc repo Audio
MEDIA_DIR = os.environ.get('KHO_MEDIA_DIR') or os.path.join(BASE_DIR, 'Media')
LINK_DIR = os.environ.get('KHO_LINK_DIR') or os.path.normpath(os.path.join(BASE_DIR, '..', 'Python', '_media_link'))

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
CHUNK = 64 * 1024

# ---------------------------------------------------------------- adapter nguồn
_adapters, _ad_lock = {}, threading.Lock()


def adapter(src):
    """Nạp src_<nguồn>.py (lười, 1 lần). Không có ⇒ None."""
    if not src or not src.replace('_', '').isalnum():
        return None
    with _ad_lock:
        if src in _adapters:
            return _adapters[src]
        mod = None
        path = os.path.join(LINK_DIR, f'src_{src}.py')
        if os.path.exists(path):
            if LINK_DIR not in sys.path:
                sys.path.insert(0, LINK_DIR)
            try:
                spec = importlib.util.spec_from_file_location(f'src_{src}', path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            except Exception as e:
                print(f'[media] Lỗi nạp adapter {src}: {e}')
                mod = None
        _adapters[src] = mod
        return mod


def src_headers(src, url):
    h = {'User-Agent': UA}
    ad = adapter(src)
    if ad and hasattr(ad, 'headers'):
        try:
            h.update(ad.headers(url) or {})
        except Exception as e:
            print(f'[media] headers({src}) lỗi: {e}')
    return h


# ---------------------------------------------------------------- danh mục
# Danh sách video chỉ để vẽ thẻ / tìm / lọc ⇒ bỏ phần chỉ trang xem cần (2026-12-12: list ~74 MB thô, 17 MB gzip, 28s qua
# Tailscale; bình luận viet69 chiếm 33 MB). Trang xem lấy đủ qua /media/item/<id>. Link có hạn (expire) cũng bỏ: trang xem
# lấy lại từ /media/item rồi mới phát; link không hạn giữ lại cho xem trước khi rê chuột.
# 2026-12-22 (A10 mở Video / Ảnh 6–8s, phần lớn là giải mã 25 MB JSON): bỏ thêm các trường web không đọc (aslug, poster, vid,
# eid, kind2, tags_orig, total — trang xem / resolve lấy đủ qua /media/item) + link trang nguồn của video (như _slim_img: cờ pg=1).
_LIST_DROP = ('comments', 'comment_count', 'desc', 'keywords', 'alt', 'media2', 'emb',  # emb: link player pornavhd, chỉ resolve cần
              'aslug', 'poster', 'vid', 'eid', 'kind2', 'tags_orig', 'total')


def _slim(it):
    d = {k: v for k, v in it.items() if k not in _LIST_DROP}
    if d.get('expire'):
        d.pop('media', None)
    elif 'expire' in d:
        del d['expire']   # False ⇒ bỏ (web chỉ xét có / không)
    if d.pop('page', None):
        d['pg'] = 1       # menu "Mở trang nguồn" / trang xem lấy page qua /media/item
    return d


def _slim_img(it):
    """Bộ ảnh: link trang nguồn (~4 MB thô / 46k bộ) chỉ nút "Mở trang nguồn" cần ⇒ bỏ, giữ cờ pg=1.
    Trang chi tiết / đọc nhận page qua /media/album/<id>; menu chuột phải lấy qua /media/item/<id>."""
    d = {k: v for k, v in it.items() if k not in ('page', 'total')}
    if 'page' in it:
        d['pg'] = 1
    return d


_LIST_WORDS = ('tags', 'authors', 'translators', 'studio')  # mảng chữ lặp nhiều ⇒ bảng chung


def _columns(lst):
    """Danh sách dạng cột (/media/list?f=2, web media.js mUncol): tên trường 1 lần, mỗi mục 1 mảng giá trị (thiếu ⇒ null,
    bỏ null cuối hàng), tag / tác giả ⇒ số thứ tự trong bảng words. Đo 2026-12-22: thô nhỏ ~1/4, A10 giải mã nhanh hơn, và
    chữ tag dùng chung 1 bản trong RAM (trước mỗi mục giữ bản riêng)."""
    cols, ci = [], {}
    for it in lst:
        for k in it:
            if k not in ci:
                ci[k] = len(cols)
                cols.append(k)
    words, wi, rows = [], {}, []

    def word(x):
        if x not in wi:
            wi[x] = len(words)
            words.append(x)
        return wi[x]
    for it in lst:
        r = [None] * len(cols)
        for k, v in it.items():
            if k in _LIST_WORDS and isinstance(v, list):
                v = [word(x) for x in v]
            r[ci[k]] = v
        while r and r[-1] is None:
            r.pop()
        rows.append(r)
    return {'v': 2, 'cols': cols, 'words': words, 'wcols': [c for c in cols if c in _LIST_WORDS], 'rows': rows}


def _child(*args, env=None):
    """Chạy `python media_proxy.py <args>` ở tiến trình riêng: việc ngốn RAM xong là trả hết RAM cho máy (2026-12-23: A10 1,8 GB,
    server phình 937 MB ⇒ Android tắt app Tailscale ⇒ web mất kết nối cả đêm). stderr đi chung nhật ký server."""
    return subprocess.Popen([sys.executable, os.path.abspath(__file__), *args], stdout=subprocess.PIPE,
                            env=dict(os.environ, KHO_MEDIA_DIR=MEDIA_DIR, KHO_LINK_DIR=LINK_DIR, PYTHONIOENCODING='utf-8', **(env or {})),
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


_OFF = 1 << 40  # vị trí 1 mục = số thứ tự file * _OFF + byte đầu dòng (1 số nguyên, nhẹ hơn tuple)


# Nguồn ẩn khỏi web + không quét hẹn giờ (anh Thai chốt 2026-12-28). Dữ liệu vẫn giữ (javhdnow tra ngày phát hành trong javcc.jsonl),
# link cũ / lịch sử vẫn mở được; muốn hiện lại ⇒ bỏ tên khỏi đây
HIDE_SRCS = {'javcc', 'xnhauvn'}


def _build_index(kind, files):
    """Đọc mọi .jsonl ⇒ vị trí từng mục + 2 body danh sách đã nén. Chỉ giữ bản gọn của mỗi mục, không giữ bình luận / mô tả."""
    slim, loc = {}, {}
    for i, f in enumerate(files):   # đọc dồn ⇒ dòng xoá / link mới ở file sau áp được lên phần cũ
        pos = 0
        try:
            with open(f, 'rb') as fh:
                for line in fh:
                    at, pos = pos, pos + len(line)
                    try:
                        it = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(it, dict) or not it.get('id'):
                        continue
                    if it.get('_del'):
                        slim.pop(it['id'], None)
                        loc.pop(it['id'], None)
                    else:
                        slim[it['id']] = (_slim if kind == 'video' else _slim_img)(it)
                        loc[it['id']] = i * _OFF + at
        except OSError as e:
            print(f'[media] Không đọc được {f}: {e}', file=sys.stderr)
    if kind == 'img':
        _fill_vids(slim)
    # dead: phim nguồn đã chết (src_pornavhd.py check) ⇒ không đưa vào danh sách web; loc vẫn có nên mở link cũ vẫn tìm ra mục
    lst = [d for d in slim.values() if not d.get('dead') and d.get('src') not in HIDE_SRCS]
    out = {'loc': loc}
    for n, data in (('', lst), ('2', _columns(lst))):
        raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        out['body' + n] = gzip.compress(raw, 6)
        out['etag' + n] = '"' + hashlib.md5(raw).hexdigest() + ('-2"' if n else '"')
    return out


class _Kind:
    """Gộp mọi <nguồn>.jsonl của 1 loại; đọc lại khi file đổi (mtime/size). Giữ sẵn body gzip + ETag.
    RAM chỉ giữ VỊ TRÍ từng mục (loc), nội dung đọc từ file khi cần (get) — trước giữ cả ~107k mục, ~500 MB."""

    def __init__(self, kind):
        self.kind, self.sig, self.files, self.loc, self.body, self.etag = kind, None, [], {}, b'', ''
        self.body2, self.etag2 = b'', ''   # dạng cột (?f=2)
        self.lock = threading.Lock()

    def _files(self):
        d = os.path.join(MEDIA_DIR, self.kind)
        if not os.path.isdir(d):
            return []
        # <nguồn>.<số>.jsonl = phần cũ tách ra (viet69 > 100 MB, GitHub chặn — 2026-12-21) ⇒ đọc TRƯỚC <nguồn>.jsonl
        def key(n):
            m = re.fullmatch(r'(.+)\.(\d+)\.jsonl', n)
            return (m.group(1), 0, int(m.group(2))) if m else (n[:-6], 1, 0)
        return [os.path.join(d, n) for n in sorted((n for n in os.listdir(d) if n.endswith('.jsonl')), key=key)]

    def refresh(self):
        files = self._files()
        sig = tuple((f, os.path.getmtime(f), os.path.getsize(f)) for f in files)
        if sig == self.sig:
            return
        with self.lock:
            if sig == self.sig:
                return
            try:
                p = _child('index', self.kind, *files)
                out = p.communicate()[0]
                if p.returncode:
                    raise RuntimeError(f'mã thoát {p.returncode}')
                r = pickle.loads(out)
            except Exception as e:
                print(f'[media] Dựng danh mục {self.kind} ở tiến trình riêng lỗi ({e}) ⇒ dựng ngay trong server')
                r = _build_index(self.kind, files)
            self.files, self.loc = files, r['loc']
            self.body, self.body2, self.etag, self.etag2 = r['body'], r['body2'], r['etag'], r['etag2']
            self.sig = sig

    def get(self, iid):
        """1 mục đủ trường, đọc thẳng từ file. File vừa bị viết lại (git, compact) ⇒ vị trí lệch ⇒ dựng lại rồi đọc lần nữa."""
        for _ in range(2):
            with self.lock:
                at, files = self.loc.get(iid), self.files
            if at is None:
                return None
            try:
                with open(files[at // _OFF], 'rb') as f:
                    f.seek(at % _OFF)
                    it = json.loads(f.readline())
                if it.get('id') == iid:
                    if self.kind == 'img':
                        _fill_vids({iid: it})
                    return it
            except (OSError, ValueError, AttributeError):
                pass
            self.sig = None
            self.refresh()
        return None


_VIDS = {}  # đường dẫn file bộ ⇒ (mtime, số video)
_VID_RE = None


def _fill_vids(items):
    """Bộ twitter chưa có trường vids (catalog cũ) ⇒ đếm link mp4 trong file bộ (nhớ theo mtime). Web dùng để mở màn lướt video."""
    import re
    global _VID_RE
    _VID_RE = _VID_RE or re.compile(r'\.(mp4|m4v|webm|mov)(\?|#|$)|video\.twimg\.com', re.I)
    for iid, it in items.items():
        if 'vids' in it or it.get('src') != 'twitter':
            continue
        f = os.path.join(MEDIA_DIR, 'img', it['src'], f'{iid}.json')
        try:
            mt = os.path.getmtime(f)
            if _VIDS.get(f, (None,))[0] != mt:
                with open(f, encoding='utf-8') as fh:
                    d = json.load(fh)
                files = d.get('files', []) if isinstance(d, dict) else d
                _VIDS[f] = (mt, sum(1 for u in files if _VID_RE.search(u)))
            it['vids'] = _VIDS[f][1]
        except (OSError, ValueError):
            pass


KINDS = {'video': _Kind('video'), 'img': _Kind('img')}


def find_item(iid):
    for k in KINDS.values():
        k.refresh()
        it = k.get(iid)
        if it:
            return k.kind, it
    return None, None


# ---------------------------------------------------------------- chặn proxy vào mạng trong
def _public_host(url):
    try:
        p = urlparse(url)
        if p.scheme not in ('http', 'https') or not p.hostname:
            return False
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        return True
    except Exception:
        return False


def _public_src(src, url):
    """_public_host, nhưng link ảnh trên host cũ đã chết của nguồn (adapter.OLD_IMG_HOSTS) ⇒ xét host mới media_url() đổi sang.
    2026-12-16: pic.jshdwz.cn bị xoá khỏi DNS ⇒ xét host cũ là 400 'bad url' trước khi kịp đổi, mất hết ảnh bìa huangguoai."""
    ad = adapter(src)
    try:
        if ad is not None and urlparse(url).hostname in getattr(ad, 'OLD_IMG_HOSTS', ()):
            url = ad.media_url(url, MEDIA_DIR) or url
    except Exception as e:
        print(f'[media] media_url({src}) lỗi: {e}')
    return _public_host(url)


_tls = threading.local()


def _session():
    s = getattr(_tls, 's', None)
    if s is None:
        s = _tls.s = requests.Session()
        s.mount('https://', requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16))
    return s


def proxy_url(src, url, rng=None, key='', d=False):
    # key: request đến qua tunnel (cổng công khai) ⇒ link con trong m3u8 cũng phải mang mã khoá
    # d: playlist con vẫn của player hls.js ⇒ giữ cờ d=1 (chế độ 'seg')
    return f'/m?s={quote(src)}&u={quote(url, safe="")}' + (f'&r={rng}' if rng else '') + (f'&k={quote(key)}' if key else '') \
        + ('&d=1' if d else '')


def rewrite_m3u8(text, base, src, key='', direct=False):
    """Mọi link trong playlist (segment, playlist con, #EXT-X-KEY / MAP / MEDIA URI=) ⇒ /m?s=..&u=<link tuyệt đối>.
    direct (adapter DIRECT_HLS = True, hoặc 'hlsjs' + player hls.js): CDN không cần header + mở CORS ⇒ để link tuyệt đối, máy xem tải thẳng
    segment / key từ CDN, không đi vòng qua server điện thoại (A10 + Tailscale là nút thắt — huangguoai 1080p ~3 Mbps)."""
    # #EXT-X-BYTERANGE (hentaivs: segment .png = 8343 byte ảnh PNG giả + MPEG-TS) ⇒ bỏ dòng BYTERANGE, đưa đoạn byte vào
    # link proxy (&r=đầu-cuối): proxy lấy đúng đoạn đó và trả như 1 file .ts thường. HLS gốc của trình duyệt (Chrome mới, Safari
    # iPhone) không phát được kiểu ảnh giả + BYTERANGE (đo 2026-12-07: lỗi MEDIA_ERR 4); hls.js thì được.
    # direct == 'seg' (pornavhd): playlist ở host KHÔNG mở CORS ⇒ playlist (master ⇒ biến thể, KEY/MAP) vẫn qua proxy, chỉ
    # segment (CDN có CORS *) để link tuyệt đối; hls.js tự cắt PNG giả đầu segment (vplayer pngStripLoader)
    seg_only = direct == 'seg'
    master = seg_only and '#EXT-X-STREAM-INF' in text
    out, br, last_end = [], None, {}
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(line)
        elif seg_only:
            if s.startswith('#'):
                out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{proxy_url(src, urljoin(base, m.group(1)), key=key, d=master)}"', line))
            else:
                out.append(proxy_url(src, urljoin(base, s), key=key, d=True) if master else urljoin(base, s))
        elif direct:  # BYTERANGE giữ nguyên: hls.js gửi Range đơn giản, không cần preflight (CDN 403 OPTIONS vẫn chạy)
            out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{urljoin(base, m.group(1))}"', line) if s.startswith('#')
                       else urljoin(base, s))
        elif s.startswith('#EXT-X-BYTERANGE:'):
            n, _, o = s.split(':', 1)[1].partition('@')
            br = (int(n), int(o) if o else None)
        elif s.startswith('#'):
            out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{proxy_url(src, urljoin(base, m.group(1)), key=key)}"', line))
        else:
            u = urljoin(base, s)
            if br:
                n, o = br
                o = last_end.get(u, 0) if o is None else o
                last_end[u] = o + n
                out.append(proxy_url(src, u, f'{o}-{o + n - 1}', key))
                br = None
            else:
                out.append(proxy_url(src, u, key=key))
    return '\n'.join(out) + '\n'


# ---------------------------------------------------------------- xử lý request (gọi từ StoryHandler)
_GZ_TYPES = ('json', 'text/', 'mpegurl', 'javascript')


def _send(h, status, body=b'', ctype='application/json; charset=utf-8', extra=None):
    # JSON / chữ / playlist > 2 KB ⇒ gzip (bộ ảnh /media/album vài trăm KB, m3u8 dài…) — trừ khi đã nén sẵn (/media/list)
    if len(body) > 2048 and any(t in ctype for t in _GZ_TYPES) and not (extra and 'Content-Encoding' in extra) \
            and 'gzip' in (h.headers.get('Accept-Encoding') or ''):
        body = gzip.compress(body, 5)
        extra = dict(extra or {}, **{'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding'})
    h.send_response(status)
    h.send_header('Content-Type', ctype)
    h.send_header('Content-Length', str(len(body)))
    h.send_header('Access-Control-Allow-Origin', '*')
    for k, v in (extra or {}).items():
        h.send_header(k, v)
    h.end_headers()
    if h.command != 'HEAD':
        h.wfile.write(body)


def _json(h, data, status=200):
    _send(h, status, json.dumps(data, ensure_ascii=False).encode('utf-8'))


_HOST = ['', 0]   # tên, giờ hết hạn


def host_name():
    """Tên thiết bị đang chạy server (web hiện thay chữ "Kho Truyện" ở logo, anh Thai 2026-12-24) — giống tên trong Tailscale:
    biến KHO_HOST_NAME ⇒ `tailscale status --json` (PC: thai-pc) ⇒ hỏi DNS Tailscale tên của IP 100.x
    (Termux không có lệnh tailscale: galaxy-a10) ⇒ tên máy Android `settings get global device_name`
    (Termux trên Android 11 không có quyền: in câu lỗi, mã thoát khác 0 ⇒ bỏ) ⇒ mã máy (a10) ⇒ model ⇒ hostname.
    Tên Tailscale nhớ luôn; tên tạm (VPN chưa bật) 60s hỏi lại."""
    if time.time() < _HOST[1]:
        return _HOST[0]
    import subprocess
    run = lambda *a: subprocess.run(list(a), capture_output=True, text=True, encoding='utf-8', timeout=5).stdout.strip()
    n = os.environ.get('KHO_HOST_NAME', '').strip()
    for exe in ('tailscale', r'C:\Program Files\Tailscale\tailscale.exe'):
        if n:
            break
        try:
            me = json.loads(run(exe, 'status', '--json') or '{}').get('Self') or {}
            n = (me.get('DNSName') or '').split('.')[0] or me.get('HostName') or ''
        except Exception:
            pass
    if not n:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(('100.100.100.100', 53))  # không gửi gì, chỉ để biết IP của máy trên đường Tailscale
                ip = s.getsockname()[0]
            if ip.startswith('100.'):
                n = socket.gethostbyaddr(ip)[0]
                n = n.split('.')[0] if n.endswith('.ts.net') else ''
        except OSError:
            pass
    keep = bool(n)
    for cmd in (('settings', 'get', 'global', 'device_name'), ('getprop', 'ro.product.device'),
                ('getprop', 'ro.product.model')):
        if n:
            break
        try:
            r = subprocess.run(list(cmd), capture_output=True, text=True, encoding='utf-8', timeout=5)
            n = r.stdout.strip()
            if r.returncode or n == 'null' or n.startswith('cmd:'):  # câu lỗi từng hiện làm tên máy trên web
                n = ''
        except Exception:
            pass
    n = n or socket.gethostname()
    _HOST[:] = [re.sub(r'[^\w.-]+', '-', n.strip().lower()).strip('-')[:32] or 'server', float('inf') if keep else time.time() + 60]
    return _HOST[0]


def handle(h, path, qs):
    """Trả True nếu là request của mode media (đã trả lời)."""
    if path == '/m':
        _proxy(h, qs.get('s', [''])[0], qs.get('u', [''])[0], qs.get('r', [''])[0],
               qs.get('k', [''])[0] if getattr(h, 'public', False) else '', qs.get('d', [''])[0] == '1')
        return True
    if not path.startswith('/media/'):
        return False
    if path == '/media/ping':
        for k in KINDS.values():
            k.refresh()
        _json(h, {'ok': True, 'video': len(KINDS['video'].loc), 'img': len(KINDS['img'].loc), 'host': host_name()})
    elif path == '/media/list':
        k = KINDS.get(qs.get('kind', ['video'])[0])
        if not k:
            _json(h, {'error': 'kind'}, 400)
            return True
        k.refresh()
        body, etag = (k.body2, k.etag2) if qs.get('f', [''])[0] == '2' else (k.body, k.etag)
        ex = {'ETag': etag, 'Cache-Control': 'no-cache', 'Access-Control-Expose-Headers': 'ETag'}
        if h.headers.get('If-None-Match') == etag:
            _send(h, 304, extra=ex)
        elif 'gzip' in (h.headers.get('Accept-Encoding') or ''):
            _send(h, 200, body, extra=dict(ex, **{'Content-Encoding': 'gzip'}))
        else:
            _send(h, 200, gzip.decompress(body), extra=ex)
    elif path.startswith('/media/item/'):
        # đủ mọi trường của 1 mục (danh sách đã bỏ bình luận / mô tả / link có hạn — xem _slim)
        kind, it = find_item(path.rsplit('/', 1)[-1])
        if not it:
            _json(h, {'error': 'Không có mục này'}, 404)
        else:
            _send(h, 200, json.dumps(it, ensure_ascii=False).encode('utf-8'), extra={'Cache-Control': 'no-cache'})
    elif path == '/media/thumb':
        _thumb(h, qs.get('s', [''])[0], qs.get('u', [''])[0])
    elif path == '/media/frame':  # trình phát nhúng đã gỡ quảng cáo + SubViet (javcc); qua tunnel dùng mã t như /media/px
        _frame(h, qs.get('u', [''])[0], qs.get('x', [''])[0] == '1')
    elif path == '/media/fx':     # khung /media/frame nhờ tải hộ (m3u8)
        fx(h, qs)
    elif path.startswith('/media/album/'):
        iid = path.rsplit('/', 1)[-1]
        kind, it = find_item(iid)
        f = it and os.path.join(MEDIA_DIR, 'img', it['src'], f'{iid}.json')
        if not f or not os.path.exists(f):
            _json(h, {'error': 'Không có bộ ảnh'}, 404)
            return True
        with open(f, 'rb') as fh:
            body = fh.read()
        if it.get('page'):  # danh sách đã bỏ page (_slim_img) ⇒ gửi kèm ở đây cho nút "Mở trang nguồn"
            try:
                d = json.loads(body)
                if isinstance(d, dict):
                    d['page'] = it['page']
                    body = json.dumps(d, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            except ValueError:
                pass
        _send(h, 200, body, extra={'Cache-Control': 'no-cache'})
    elif path == '/media/find':  # tìm tiếng Việt ra mọi thứ tiếng, cả 3 mode (kho_find.py)
        import kho_find
        _json(h, kho_find.find(qs.get('q', [''])[0]))
    elif path == '/media/update':
        _json(h, update_media())
    elif path == '/media/upd':  # nút "Cập nhật từ GitHub": code + web + truyện + link (kho_update.py, chạy nền)
        import kho_update
        _json(h, kho_update.start(full=qs.get('full', [''])[0] == '1'))
    elif path == '/media/upd/state':
        import kho_update
        _json(h, kho_update.status())
    elif path == '/media/add':
        _json(h, start_add(qs.get('u', [''])[0], qs.get('f', [''])[0]))
    elif path == '/media/add/log':
        f = qs.get('from', ['0'])[0]
        _json(h, add_status(int(f) if f.isdigit() else 0))
    elif path == '/media/sched':
        _json(h, sched_info())
    elif path == '/media/sched/set':
        _json(h, sched_set(qs.get('on', [''])[0], qs.get('h', [''])[0]))
    elif path == '/media/sched/run':
        _json(h, start_scan(_sched_cfg()['on'], 'quét ngay', full=FULL_SRCS if qs.get('full', [''])[0] == '1' else ()))
    elif path.startswith('/media/resolve/'):
        _resolve(h, path.rsplit('/', 1)[-1])
    elif path.startswith('/media/sub/ahead/'):
        # web đang xem phim chưa đủ phụ đề ⇒ báo chỗ đang xem; PC OCR trước đoạn sắp tới (sub_ahead.py)
        iid = path.rsplit('/', 1)[-1]
        try:
            t = float(qs.get('t', ['0'])[0])
        except ValueError:
            t = 0.0
        if not re.fullmatch(r'[0-9A-Za-z_-]{1,64}', iid):
            _json(h, {'ok': False}, 400)
            return True
        # phim JAV ⇒ phụ đề subtitlecat theo mã (jav_sub.py), không đọc chữ trên hình
        import jav_sub
        _, it = find_item(iid)
        if jav_sub.is_jav(it):
            _send(h, 200, json.dumps(jav_sub.ping(iid, it, t)).encode(), extra={'Cache-Control': 'no-store'})
            return True
        try:
            import sub_ahead
            _send(h, 200, json.dumps(sub_ahead.ping(iid, t)).encode(), extra={'Cache-Control': 'no-store'})
        except ImportError as e:
            _json(h, {'ok': False, 'why': str(e)})
    elif path.startswith('/media/sub/'):
        # Phụ đề tiếng Việt do video_sub.py làm trên PC (OCR phụ đề cứng + Google Dịch) ⇒ Media/sub/<id>.vtt
        m = re.fullmatch(r'/media/sub/([0-9A-Za-z_-]{1,64})\.vtt', path)
        f = m and os.path.join(MEDIA_DIR, 'sub', m.group(1) + '.vtt')
        if not f or not os.path.exists(f):
            _send(h, 404, b'', 'text/plain')
            return True
        with open(f, 'rb') as fh:
            _send(h, 200, fh.read(), 'text/vtt; charset=utf-8', {'Cache-Control': 'no-cache'})
    else:
        _json(h, {'error': 'Not found'}, 404)
    return True


# ---------------------------------------------------------------- đồng bộ Media với GitHub (2026-12-08)
# Điện thoại: Media là bản sparse checkout riêng start.sh tạo (~/kho/repo). Link thêm trên điện thoại (nút "Thêm link")
# được commit ⇒ đẩy lên GitHub ⇒ PC git pull là có. git_sync():
#   - có commit chưa đẩy ⇒ lấy bản mới nhất của GitHub, cherry-pick commit của mình lên trên rồi push (đẩy lỗi ⇒ giữ
#     commit, lần sau đẩy tiếp — KHÔNG reset --hard xoá mất link chưa đẩy như trước).
#   - không có ⇒ reset --hard về GitHub như cũ (bỏ link e-hentai / video server tự lấy lại — sống vài giờ, lấy lại được).
# Trên PC Media nằm trong repo chính ⇒ không đụng (reset --hard ở đó là xoá mất code đang sửa).
SECRET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tunnel_secret.json')
_git_lock = threading.Lock()


def _repo():
    return os.path.dirname(os.path.abspath(MEDIA_DIR))


def _git(*a, timeout=180):
    import subprocess
    return subprocess.run(['git', '-C', _repo(), *a], capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout)


def is_phone_repo():
    try:
        return _git('config', '--get', 'core.sparseCheckout').stdout.strip() == 'true'
    except Exception:
        return False


def _push_auth():
    """Token GitHub trong tunnel_secret.json (token gh có quyền repo) ⇒ header cho git push; không ghi token vào .git/config."""
    import base64
    try:
        with open(SECRET_FILE, encoding='utf-8') as f:
            tok = json.load(f).get('token') or ''
    except (OSError, ValueError):
        tok = ''
    tok = os.environ.get('KHO_GH_TOKEN') or tok
    if not tok:
        return None
    b = base64.b64encode(f'x-access-token:{tok}'.encode()).decode()
    return ['-c', f'http.https://github.com/.extraheader=AUTHORIZATION: basic {b}']


def git_commit(paths, msg):
    """Commit đúng các file / thư mục thêm link vừa ghi (file bộ mới chưa theo dõi + jsonl), không kéo theo file bộ
    e-hentai server tự làm mới link. Trả True nếu có commit."""
    rel = [os.path.relpath(p, _repo()).replace(os.sep, '/') for p in paths if os.path.exists(p)]
    if not rel:
        return False
    files = [r for r in rel if not os.path.isdir(os.path.join(_repo(), r))]
    for d in (r for r in rel if r not in files):  # thư mục bộ ảnh: chỉ file MỚI
        files += [ln for ln in _git('ls-files', '-o', '--exclude-standard', '--', d).stdout.splitlines() if ln]
    if not files:
        return False
    for i in range(0, len(files), 200):
        r = _git('add', '--', *files[i:i + 200])
        if r.returncode:
            raise RuntimeError('git add lỗi: ' + (r.stderr or r.stdout).strip()[:300])
    if _git('diff', '--cached', '--quiet').returncode == 0:
        return False
    r = _git('-c', 'user.name=Huuthaia2', '-c', 'user.email=Huuthaia2@users.noreply.github.com', 'commit', '-q', '-m', msg)
    if r.returncode:
        raise RuntimeError('git commit lỗi: ' + (r.stderr or r.stdout).strip()[:300])
    return True


def _merge_jsonl(path):
    """Ghép xung đột 1 file *.jsonl theo id (lỗi thật 2026-12-18: quét đêm trên máy + PC cùng sửa pat / huangguoai.jsonl
    ⇒ cherry-pick kẹt, các lần quét sau không lên GitHub). Giữ nguyên mọi dòng bản GitHub; mục chỉ máy sửa ⇒ lấy bản máy;
    cả 2 cùng sửa ⇒ giữ bản GitHub; mục mới trên máy ⇒ thêm cuối."""
    import subprocess

    def stage(n):
        r = subprocess.run(['git', '-C', _repo(), 'show', f':{n}:{path}'], capture_output=True)
        return [ln for ln in r.stdout.decode('utf-8').split('\n') if ln.strip()] if r.returncode == 0 else []

    def key(ln):
        try:
            return json.loads(ln).get('id') or ln
        except (ValueError, AttributeError):
            return ln
    ours = stage(2)
    base, theirs = ({key(ln): ln for ln in stage(n)} for n in (1, 3))
    keys = {key(ln) for ln in ours}
    out = [theirs[k] if k in theirs and theirs[k] != base.get(k) and ln == base.get(k) else ln
           for ln, k in ((ln, key(ln)) for ln in ours)]
    out += [ln for k, ln in theirs.items() if k not in keys and k not in base]
    with open(os.path.join(_repo(), path), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(out) + '\n')


def _pick_commit(c):
    """cherry-pick 1 commit link của máy; xung đột chỉ ở *.jsonl ⇒ tự ghép theo id. Trả lỗi (str) hoặc ''."""
    who = ('-c', 'user.name=Huuthaia2', '-c', 'user.email=Huuthaia2@users.noreply.github.com')
    r = _git(*who, 'cherry-pick', '--keep-redundant-commits', c)
    if not r.returncode:
        return ''
    bad = _git('-c', 'core.quotepath=false', 'diff', '--name-only', '--diff-filter=U').stdout.split('\n')
    bad = [b for b in bad if b]
    if not bad or not all(b.endswith('.jsonl') for b in bad):
        return (r.stderr or r.stdout).strip()[:200]
    for b in bad:
        _merge_jsonl(b)
    _git('add', '--sparse', '--', *bad)
    r2 = _git(*who, '-c', 'core.editor=true', 'cherry-pick', '--continue')
    if r2.returncode:
        return (r2.stderr or r2.stdout).strip()[:200]
    print(f'[media] ghép theo id: {", ".join(bad)}')
    return ''


def git_sync():
    """Kéo bản Media mới nhất từ GitHub + đẩy commit link thêm trên điện thoại. Trả dict kết quả cho web."""
    if not is_phone_repo():
        return {'ok': False, 'pc': True, 'err': 'Server này dùng thư mục Media trên máy (PC) — link lưu thẳng vào Media, tự commit + push git.'}
    if not _git_lock.acquire(blocking=False):
        return {'ok': False, 'err': 'Đang đồng bộ git, chờ chút.'}
    import fcntl  # khoá giữa các TIẾN TRÌNH: server (tự cập nhật) và `media_proxy.py sync` của _restart.sh / start.sh
    lockf = open(os.path.join(_repo(), '.git', 'kho_sync.lock'), 'w')
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lockf.close()
        _git_lock.release()
        return {'ok': False, 'err': 'Tiến trình khác đang đồng bộ git, chờ chút.'}
    try:
        # Lệnh git bị Android tắt ngang để sót index.lock ⇒ mọi lần reset sau đều hỏng (lỗi thật 2026-12-25). Lệnh git tối đa 600s
        # (reset tải danh mục mới, 12 MB từng quá 180s — 2026-12-26) ⇒ khoá cũ hơn 15 phút là khoá sót.
        lock = os.path.join(_repo(), '.git', 'index.lock')
        if os.path.exists(lock) and time.time() - os.path.getmtime(lock) > 900:
            os.remove(lock)
            print('[media] Gỡ .git/index.lock sót')
        old = _git('rev-parse', 'HEAD').stdout.strip()
        mine = _git('rev-list', '--reverse', 'origin/main..HEAD').stdout.split()  # commit link chưa đẩy
        r = _git('fetch', '-q', '--depth', '1', 'origin', 'main')
        if r.returncode:
            return {'ok': False, 'err': 'git fetch lỗi (mất mạng?): ' + (r.stderr or r.stdout).strip()[:300], 'pending': len(mine)}
        if mine:
            # Repo nông (depth 1) không thấy lịch sử GitHub ⇒ commit ĐÃ có trên GitHub vẫn lọt vào "mine" ⇒ ghép lại bị trùng,
            # kẹt luôn các lần quét sau (lỗi thật 2026-12-18) ⇒ kéo thêm lịch sử từ ngày commit cũ nhất rồi bỏ commit đã có.
            ct = _git('log', '-1', '--format=%ct', mine[0]).stdout.strip()
            if ct.isdigit():
                since = time.strftime('%Y-%m-%d', time.localtime(int(ct) - 2 * 86400))
                _git('fetch', '-q', f'--shallow-since={since}', 'origin', 'main')
            mine = [c for c in mine if _git('merge-base', '--is-ancestor', c, 'origin/main').returncode]
        if mine:
            _git('branch', '-f', 'kho-local', 'HEAD')  # giữ chỗ để quay lại nếu ghép lỗi
        r = _git('reset', '-q', '--hard', 'origin/main', timeout=600)
        if r.returncode:  # trước không kiểm ⇒ kẹt ở bản cũ mà vẫn báo ok (lỗi thật 2026-12-25)
            return {'ok': False, 'pending': len(mine), 'err': 'git reset lỗi: ' + (r.stderr or r.stdout).strip()[:300]}
        _git('clean', '-qfd', '-e', '/Media/sub/')  # giữ phụ đề máy này tự làm (chưa có trên GitHub) — trước đây mỗi lần cập nhật là mất sạch
        for c in mine:
            err = _pick_commit(c)
            if err:
                _git('cherry-pick', '--abort')
                _git('reset', '-q', '--hard', 'kho-local')
                return {'ok': False, 'pending': len(mine),
                        'err': 'Link thêm trên điện thoại trùng chỗ với bản GitHub, chưa ghép được — vẫn giữ trên máy: ' + err}
        pushed = 0
        if mine:
            auth = _push_auth()
            if not auth:
                return {'ok': False, 'pending': len(mine), 'err': 'tunnel_secret.json chưa có token GitHub ⇒ chưa đẩy được link lên git.'}
            r = _git(*auth, 'push', '-q', 'origin', 'HEAD:main')
            if r.returncode:
                msg = (r.stderr or r.stdout).strip()
                hint = (' — token trong tunnel_secret.json thiếu quyền "repo" (token chỉ có quyền gist không đẩy được)'
                        if re.search(r'403|denied|not allowed|Authentication failed', msg, re.I) else '')
                return {'ok': False, 'pending': len(mine), 'err': f'git push lỗi{hint} — giữ trên máy, lần sau đẩy tiếp: ' + msg[:300]}
            _git('update-ref', 'refs/remotes/origin/main', 'HEAD')
            pushed = len(mine)
        new = _git('rev-parse', 'HEAD').stdout.strip()
    except Exception as e:
        return {'ok': False, 'err': f'Không chạy được git: {e}'}
    finally:
        lockf.close()  # đóng file ⇒ nhả flock
        _git_lock.release()
    for k in KINDS.values():
        k.refresh()
    print(f'[media] Đồng bộ git: {old[:8]} ⇒ {new[:8]}, đẩy {pushed} commit')
    return {'ok': True, 'changed': old != new, 'commit': new[:8], 'pushed': pushed,
            'video': len(KINDS['video'].loc), 'img': len(KINDS['img'].loc)}


def update_media():
    """Nút "Cập nhật link mới cho server": không tắt server, link tunnel giữ nguyên."""
    if _add['run']:
        return {'ok': False, 'err': 'Đang thêm link, chờ xong rồi cập nhật.'}
    return git_sync()


# ---------------------------------------------------------------- thêm link từ web (nút "Thêm link", 2026-12-08)
# Dán link trên web ⇒ server (điện thoại) tự nhận nguồn theo tên miền ⇒ add_links() của src_<nguồn>.py y như ô
# "Thêm tay" của lay_link_gui.py trên PC ⇒ ghi vào Media ⇒ commit + đẩy GitHub. Chạy nền, web hỏi /media/add/log.
_add = {'run': False, 'log': [], 'base': 0, 'res': None}
_add_lock = threading.Lock()
_ADD_MAX_LOG = 400


def _add_log(s):
    print('[thêm link]', s)
    with _add_lock:
        _add['last'] = time.time()
        _add['log'].append(str(s))
        cut = len(_add['log']) - _ADD_MAX_LOG
        if cut > 0:
            del _add['log'][:cut]
            _add['base'] += cut


def _host(u):
    h = (urlparse(u).hostname or '').lower()
    return h[4:] if h.startswith('www.') else h


def _sources():
    """Mọi src_*.py có add_links ⇒ [(tên miền, adapter)]. Nguồn nạp lỗi (thiếu thư viện trên Termux) bị bỏ qua."""
    out = []
    for n in sorted(os.listdir(LINK_DIR)) if os.path.isdir(LINK_DIR) else []:
        if n.startswith('src_') and n.endswith('.py'):
            ad = adapter(n[4:-3])
            if ad and hasattr(ad, 'add_links') and getattr(ad, 'HOME', ''):
                hosts = {_host(ad.HOME)} | {d.lower() for d in getattr(ad, 'DOMAINS', ())}
                if 'x.com' in hosts:
                    hosts.add('twitter.com')
                out += [(h, ad) for h in hosts if h]
    return out


def _pick(link, srcs):
    h = _host(link)
    for dom, ad in srcs:
        if h == dom or h.endswith('.' + dom):
            return ad
    return None


def _mc():
    """Nạp media_catalog (gọi TRƯỚC khi nạp adapter: adapter import media_catalog, mà nó đọc KHO_MEDIA_DIR lúc import)."""
    os.environ.setdefault('KHO_MEDIA_DIR', MEDIA_DIR)  # ⇒ ghi đúng thư mục server đang đọc
    if LINK_DIR not in sys.path:
        sys.path.insert(0, LINK_DIR)
    import media_catalog as mc
    return mc


def _begin():
    """Giữ chỗ chạy nền (thêm link / quét mới dùng chung nhật ký) ⇒ vị trí log bắt đầu, hoặc None nếu đang chạy việc khác."""
    ku = sys.modules.get('kho_update')
    with _add_lock:
        if _add['run'] or (ku and ku._st['run']):  # đang cập nhật từ GitHub (git reset) ⇒ chờ
            return None
        _add.update(run=True, res=None)
        _add['base'] += len(_add['log'])
        _add['log'] = []
        return _add['base']


def start_add(text, folder=''):
    try:
        mc = _mc()
    except Exception as e:
        return {'ok': False, 'err': f'Không nạp được media_catalog ở {LINK_DIR}: {e}'}
    links = mc.split_links(text)
    if not links:
        return {'ok': False, 'err': 'Không thấy link nào (link phải bắt đầu bằng http).'}
    srcs = _sources()
    groups, bad = {}, []
    for u in links:
        ad = _pick(u, srcs)
        if ad:
            groups.setdefault(ad.SRC, (ad, []))[1].append(u)
        else:
            bad.append(u)
    if not groups:
        names = ', '.join(sorted({d for d, _ in srcs})) or '(chưa có nguồn nào nạp được)'
        return {'ok': False, 'err': f'Không nhận ra nguồn của link. Nguồn hỗ trợ: {names}'}
    frm = _begin()
    if frm is None:
        return {'ok': False, 'err': 'Server đang thêm link / quét mới / cập nhật từ GitHub, chờ xong đã.'}
    threading.Thread(target=_run_add, args=(mc, groups, bad, folder.strip().strip('/')), daemon=True).start()
    return {'ok': True, 'from': frm}


def _heartbeat():
    """Adapter im lâu (đang lấy link từng ảnh / từng trang) ⇒ cứ 20s báo "vẫn đang chạy" cho web biết chưa treo."""
    t0 = time.time()
    while _add['run']:
        time.sleep(2)
        if _add['run'] and time.time() - _add.get('last', t0) >= 20:
            sec = int(time.time() - t0)
            _add_log(f'   … vẫn đang chạy ({sec // 60} phút {sec % 60}s)' if sec >= 60 else f'   … vẫn đang chạy ({sec}s)')


def _run_add(mc, groups, bad, folder=''):
    res = {'added': 0}
    _add['last'] = time.time()
    threading.Thread(target=_heartbeat, daemon=True).start()
    try:
        for u in bad:
            _add_log(f'[!] Bỏ qua (không nhận ra nguồn): {u}')
        paths = []
        for src, (ad, links) in groups.items():
            _add_log(f'===== {ad.NAME}: {len(links)} link =====')
            try:
                cat = mc.Catalog(ad.KIND, ad.SRC)
                before = len(cat.items)
                kw = {}
                if folder:  # ô "Thư mục" trên web ⇒ chỉ nguồn có tham số folder (e-hentai, buondua) mới hiểu
                    if 'folder' in inspect.signature(ad.add_links).parameters:
                        kw['folder'] = folder
                    else:
                        _add_log(f'[!] {ad.NAME} chưa hỗ trợ chọn thư mục — lưu như cũ')
                ad.add_links(cat, '\n'.join(links), _add_log, lambda: False, False, **kw)
                n = len(cat.items) - before
                res['added'] += n
                _add_log(f'===== {ad.NAME}: xong, +{n} mục mới (tổng {len(cat.items)}) =====')
            except Exception as e:
                _add_log(f'[LỖI] {ad.NAME}: {type(e).__name__}: {e}')
            paths += _src_paths(mc, ad)
        _commit_push(paths, res, 'Media: thêm link từ điện thoại')
    finally:
        with _add_lock:
            _add.update(run=False, res=res)


def _src_paths(mc, ad):
    """File / thư mục 1 nguồn có thể ghi khi lấy link ⇒ đưa vào commit (cái nào không có thì git_commit bỏ qua)."""
    base = os.path.join(mc.MEDIA_DIR, ad.KIND)
    return [os.path.join(base, ad.SRC + '.jsonl'), os.path.join(base, ad.SRC), os.path.join(base, ad.SRC + '.scan.json'),
            os.path.join(mc.MEDIA_DIR, 'them_tay', ad.SRC + '.txt')]


def _commit_push(paths, res, msg, made=False):
    """made=True: đã có commit chờ sẵn (quét hẹn giờ commit từng nguồn) ⇒ vẫn đẩy dù lần này không có gì mới."""
    for k in KINDS.values():
        k.refresh()
    if is_phone_repo():
        try:
            if git_commit(paths, msg) or made:
                _add_log('Đẩy link mới lên GitHub...')
                g = git_sync()
                res['git'] = g
                _add_log(f'Đã đẩy lên GitHub ({g.get("commit")}) — PC git pull là có.' if g.get('ok')
                         else '[!] ' + g.get('err', 'git lỗi'))
            else:
                _add_log('Không có link mới để đẩy lên GitHub.')
        except Exception as e:
            _add_log(f'[!] Git: {e}')
    else:
        _add_log('Đã lưu vào Media trên máy (PC) — tự commit + push git.')


def add_status(frm):
    with _add_lock:
        i = max(0, frm - _add['base'])
        return {'run': _add['run'], 'lines': _add['log'][i:], 'next': _add['base'] + len(_add['log']), 'res': _add['res']}


# ---------------------------------------------------------------- hẹn giờ quét mục mới mỗi ngày (2026-12-11)
# Anh Thai tích nguồn trên web (nút "Hẹn giờ quét") ⇒ mỗi ngày tới giờ đã chọn, server (A10) chạy scan_new() từng nguồn
# y như nút "Quét mới" của lay_link_gui.py trên PC ⇒ commit + đẩy GitHub như "Thêm link". Máy tắt / server tắt lúc tới
# giờ ⇒ bật lên trong ngày vẫn chạy bù. Nhật ký chung với "Thêm link" (/media/add/log) ⇒ 2 việc không chạy cùng lúc.
SCHED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'media_sched.json')  # riêng từng máy, không git
# e-hentai quét được từ 2026-12-20 (link danh sách dán ở "Thêm tay" được nhớ + kiểm tra bản mới hơn) ⇒ không bỏ nguồn nào
# javcc: tự quét diễn viên đã lưu để lấy phim mới (anh Thai chốt 2026-12-25). javhdporn cần Playwright ⇒ chỉ quét trên PC
SCHED_SKIP = {'javhdporn'} | HIDE_SRCS
FULL_SRCS = ('buondua', 'huangguoai', 'javcc', 'taiav', 'viet69', 'xnhauvn')  # nguồn có phân biệt quét nhanh / đầy đủ (mc.full_scan)


def _sched_cfg():
    try:
        with open(SCHED_FILE, encoding='utf-8') as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    c.setdefault('on', [])
    c.setdefault('hour', 3)
    return c


def _sched_save(c):
    tmp = SCHED_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.replace(tmp, SCHED_FILE)


def sched_info():
    """Các nguồn có thể tích (ok=False: nạp lỗi trên máy này, vd vinahentai thiếu curl_cffi trên Termux) + cấu hình."""
    try:
        _mc()
    except Exception as e:
        return {'ok': False, 'err': f'Không nạp được media_catalog ở {LINK_DIR}: {e}'}
    srcs = []
    for n in sorted(os.listdir(LINK_DIR)):
        src = n[4:-3]
        if n.startswith('src_') and n.endswith('.py') and src not in SCHED_SKIP:
            ad = adapter(src)
            srcs.append({'src': src, 'name': getattr(ad, 'NAME', '') or src, 'kind': getattr(ad, 'KIND', ''),
                         'ok': bool(ad and hasattr(ad, 'scan_new'))})
    return {'ok': True, **_sched_cfg(), 'srcs': srcs, 'run': _add['run']}


def sched_set(on, hour):
    c = _sched_cfg()
    c['on'] = [s for s in dict.fromkeys(on.split(',')) if s and s not in SCHED_SKIP and adapter(s)]
    if hour.isdigit() and 0 <= int(hour) <= 23:
        c['hour'] = int(hour)
    if time.localtime().tm_hour >= c['hour']:  # giờ hôm nay đã qua ⇒ lần đầu là ngày mai (muốn chạy luôn: "Quét ngay")
        c['day'] = time.strftime('%Y-%m-%d')
    elif c.get('last', {}).get('at', '')[:10] != time.strftime('%Y-%m-%d'):
        c.pop('day', None)  # dời giờ ra sau (vd 3h ⇒ 12h lúc 10h): bỏ dấu "hôm nay xong rồi" của lần đặt trước, không thì hôm nay bị bỏ qua
    _sched_save(c)
    return sched_info()


def start_scan(srcs, why, full=()):
    """full = các nguồn quét đầy đủ, còn lại quét nhanh."""
    try:
        mc = _mc()
    except Exception as e:
        return {'ok': False, 'err': f'Không nạp được media_catalog ở {LINK_DIR}: {e}'}
    ads = [a for a in (adapter(s) for s in srcs if s not in SCHED_SKIP) if a and hasattr(a, 'scan_new')]
    if not ads:
        return {'ok': False, 'err': 'Chưa tích nguồn nào quét được.'}
    frm = _begin()
    if frm is None:
        return {'ok': False, 'err': 'Server đang thêm link / quét mới / cập nhật từ GitHub, chờ xong đã.'}
    threading.Thread(target=_run_scan, args=(mc, ads, why, full), daemon=True).start()
    return {'ok': True, 'from': frm}


def _scan_child(src, full=False):
    """Quét 1 nguồn ở tiến trình riêng ⇒ (số mục mới, tổng). Mỗi dòng stdout: "@log <json>" / "@end <json>" / chữ adapter tự in."""
    p, end = _child('scan', src, env={'KHO_SCAN_FULL': '1' if full else ''}), None
    with p.stdout:
        for b in p.stdout:
            s = b.decode('utf-8', 'replace').rstrip('\r\n')
            if s.startswith('@log '):
                _add_log(json.loads(s[5:]))
            elif s.startswith('@end '):
                end = json.loads(s[5:])
            elif s:
                print(s)
    code = p.wait()
    if not end:
        raise RuntimeError(f'tiến trình quét dừng giữa chừng (mã {code})')
    if 'err' in end:
        raise RuntimeError(end['err'])
    return end['n'], end['total']


def _scan_main(src):
    """python media_proxy.py scan <nguồn> (do _scan_child gọi)."""
    lock = threading.Lock()   # adapter ghi log từ nhiều luồng ⇒ 1 dòng / lần ghi, không xen nhau

    def out(tag, v):
        with lock:
            sys.stdout.write(f'\n@{tag} {json.dumps(v, ensure_ascii=False)}\n')
            sys.stdout.flush()
    try:
        mc = _mc()
        ad = adapter(src)
        cat = mc.Catalog(ad.KIND, ad.SRC)
        before = len(cat.items)
        ad.scan_new(cat, lambda s='': out('log', str(s)), lambda: False)
        out('end', {'n': len(cat.items) - before, 'total': len(cat.items)})
    except Exception as e:
        out('end', {'err': f'{type(e).__name__}: {e}'})


def _full_due(c):
    """Nguồn quét ĐẦY ĐỦ (vớt mục sót) đêm nay: mỗi đêm tối đa 1 nguồn, mỗi nguồn 7 ngày 1 lần, lâu chưa quét nhất đi trước ⇒ {nguồn}.
    Trước quét đầy đủ mọi nguồn vào Chủ nhật ⇒ hơn 2 tiếng, A10 cạn RAM, Android tắt cả Termux (lỗi thật 2026-12-27)."""
    old = time.strftime('%Y-%m-%d', time.localtime(time.time() - 7 * 86400))
    done = c.get('fulls') or {}
    due = [s for s in FULL_SRCS if s in c['on'] and s not in SCHED_SKIP and done.get(s, '') <= old]
    return {min(due, key=lambda s: done.get(s, ''))} if due else set()


def _translate_new(paths):
    """Dịch sẵn tiêu đề / tag mục mới ⇒ ô tìm tiếng Việt thấy được (tr_vi.py, tiến trình riêng; ghi Media/vi, commit chung)."""
    import tr_vi
    try:
        r = subprocess.run([sys.executable, tr_vi.__file__], stdout=subprocess.PIPE, timeout=1200, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                           env=dict(os.environ, KHO_MEDIA_DIR=MEDIA_DIR, KHO_LINK_DIR=LINK_DIR, PYTHONIOENCODING='utf-8'))
        for ln in r.stdout.decode('utf-8', 'replace').splitlines()[-3:]:
            _add_log(ln)
        paths.append(tr_vi.path(MEDIA_DIR))
    except Exception as e:
        _add_log(f'[!] Dịch tiêu đề mới: {type(e).__name__}: {e}')


def _run_scan(mc, ads, why, full=()):
    res, msg, made = {'added': 0, 'src': {}}, f'Media: quét mới trên điện thoại ({why})', False
    _add['last'] = time.time()
    threading.Thread(target=_heartbeat, daemon=True).start()
    try:
        _add_log(f'⏰ Quét mục mới ({why}, {"đầy đủ: " + ", ".join(full) if full else "nhanh"}): {", ".join(a.NAME for a in ads)}')
        paths = []
        for ad in ads:
            _add_log(f'===== {ad.NAME}: quét mục mới =====')
            try:
                n, total = _scan_child(ad.SRC, ad.SRC in full)
                res['added'] += n
                res['src'][ad.SRC] = n
                _add_log(f'===== {ad.NAME}: xong, +{n} mục mới (tổng {total}) =====')
            except Exception as e:
                res['src'][ad.SRC] = f'lỗi: {type(e).__name__}: {e}'[:200]
                _add_log(f'[LỖI] {ad.NAME}: {type(e).__name__}: {e}')
            # commit ngay từng nguồn (đẩy 1 lần ở cuối): Android tắt Termux giữa chừng thì git_sync lúc bật lại vẫn giữ và đẩy được,
            # chưa commit là bị reset --hard xoá (lỗi thật 2026-12-27: suýt mất 754 link)
            if is_phone_repo():
                try:
                    made = git_commit(_src_paths(mc, ad), msg) or made
                except Exception as e:
                    _add_log(f'[!] Git: {e}')
            paths += _src_paths(mc, ad)
        if res['added']:
            _translate_new(paths)
        _commit_push(paths, res, msg, made)
    finally:
        try:
            c = _sched_cfg()
            c['last'] = {'at': time.strftime('%Y-%m-%d %H:%M'), 'why': why, 'added': res['added'], 'src': res['src']}
            _sched_save(c)
        except Exception as e:
            print('[hẹn giờ] không ghi được kết quả:', e)
        with _add_lock:
            _add.update(run=False, res=res)


def _sched_loop():
    while True:
        time.sleep(60)
        try:
            c = _sched_cfg()
            today = time.strftime('%Y-%m-%d')
            if c['on'] and time.localtime().tm_hour >= c['hour'] and c.get('day') != today and not _add['run']:
                full = _full_due(c)
                r = start_scan(c['on'], 'hẹn giờ', full)
                if r.get('ok'):
                    c = _sched_cfg()
                    c['day'] = today
                    c['fulls'] = {**(c.get('fulls') or {}), **{s: today for s in full}}  # ghi lúc BẮT ĐẦU: nguồn làm sập máy không lặp lại mỗi đêm
                    _sched_save(c)
                else:
                    print('[hẹn giờ]', r.get('err'))
        except Exception as e:
            print('[hẹn giờ] lỗi:', e)


def start_sched():
    threading.Thread(target=_sched_loop, daemon=True).start()
    # nạp sẵn danh mục ngay lúc bật server (A10 mất ~12s) ⇒ lần mở web / video đầu tiên khỏi đứng chờ
    threading.Thread(target=lambda: [k.refresh() for k in KINDS.values()], daemon=True).start()
    import kho_find
    kho_find.start()


# ---------------------------------------------------------------- lịch sử đọc dùng chung (2026-12-09)
# Web KHÔNG cần token nữa (anh Thai chốt: chỉ 1 người dùng). Bản gốc vẫn ở Gist (web đọc không cần token để biết link
# server + lấy lịch sử khi server tắt). Ghi thì qua server: POST /media/hist (body = lịch sử của máy đó) ⇒ gộp từng mục
# (t lớn hơn thắng, mục xoá cũng mang t) ⇒ trả bản gộp; server ghi lên Gist bằng token của nó, gom HIST_PUSH giây / lần.
HIST_FILE = 'kho-truyen-history.json'
HIST_PUSH = 20
HIST_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'media_hist.json')  # riêng từng máy, không git
HIST_GAP = 45   # 2 lần ghi Gist cách nhau ít nhất chừng này (đang nghe ⇒ web gửi 15 giây / lần, mỗi lần ghi Gist ~100 KB)
# rev / kr: số bản tăng dần + số bản lúc từng mục đổi ⇒ web gửi rev lần trước, server chỉ trả mục đổi từ đó (2026-12-28)
_hist = {'data': None, 'pulled': 0.0, 'timer': None, 'pushed': 0.0, 'rev': 0, 'kr': {}, 'boot': format(int(time.time() * 1000), 'x')}
_hist_lock = threading.Lock()


def _gist_cfg():
    try:
        with open(SECRET_FILE, encoding='utf-8') as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return None
    return cfg if cfg.get('token') and cfg.get('gist_id') else None


def _gist(cfg, method='GET', body=None):
    r = requests.request(method, 'https://api.github.com/gists/' + cfg['gist_id'], json=body, timeout=20,
                         headers={'Authorization': 'Bearer ' + cfg['token'], 'Accept': 'application/vnd.github+json',
                                  'User-Agent': 'kho-truyen'})
    r.raise_for_status()
    return r.json()


def _hist_merge(dst, src):
    n = 0
    for k, v in (src or {}).items():
        if isinstance(v, dict) and (k not in dst or (v.get('t') or 0) > (dst[k].get('t') or 0)):
            dst[k] = v
            n += 1
            if dst is _hist['data']:
                _hist['kr'][k] = _hist['rev'] + 1
    if n and dst is _hist['data']:
        _hist['rev'] += 1
    return n


def _hist_push():
    cfg = _gist_cfg()
    with _hist_lock:
        _hist['timer'] = None
        _hist['pushed'] = time.time()
    for _ in range(3):
        try:
            g = _hist_pull(cfg)   # gộp bản đang có trên Gist trước khi ghi ⇒ không xoá mất mục server khác (PC / điện thoại) vừa ghi
            with _hist_lock:
                if _hist_merge(_hist['data'], g):
                    _hist_save()
                body = json.dumps(_hist['data'], ensure_ascii=False)
            _gist(cfg, 'PATCH', {'files': {HIST_FILE: {'content': body}}})
            return
        except Exception as e:
            print(f'[hist] Ghi Gist lỗi: {e}')
            time.sleep(5)
    _hist_later(60)   # mạng lỗi ⇒ để sau ghi lại


def _hist_later(delay):
    delay = max(delay, _hist['pushed'] + HIST_GAP - time.time())
    with _hist_lock:
        if not _hist['timer']:
            t = _hist['timer'] = threading.Timer(delay, _hist_push)
            t.daemon = True
            t.start()


def _hist_pull(cfg):
    """Đọc bản lịch sử trên Gist."""
    f = (_gist(cfg).get('files') or {}).get(HIST_FILE) or {}
    txt = f.get('content') or ''
    if f.get('truncated'):
        txt = requests.get(f['raw_url'], timeout=20).text
    return json.loads(txt or '{}')


def _hist_save():
    """Lưu bản chung ngay trên máy (gọi khi đang giữ _hist_lock): server bật lại trước khi kịp ghi Gist cũng không mất."""
    try:
        with open(HIST_LOCAL + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(_hist['data'], f, ensure_ascii=False)
        os.replace(HIST_LOCAL + '.tmp', HIST_LOCAL)
    except OSError as e:
        print(f'[hist] không lưu được trên máy: {e}')


def _hist_pull_bg(cfg):
    try:
        g = _hist_pull(cfg)
    except Exception as e:
        print(f'[hist] đọc Gist lỗi (vẫn dùng bản trên máy): {e}')
        return
    with _hist_lock:
        if _hist_merge(_hist['data'], g):
            _hist_save()
        newer = any((v.get('t') or 0) > ((g.get(k) or {}).get('t') or 0) for k, v in _hist['data'].items())
    if newer:   # lần trước tắt server trước khi kịp ghi Gist
        _hist_later(HIST_PUSH)


def hist_sync(remote, rev=None):
    """Gộp lịch sử máy gửi lên vào bản chung, trả bản chung (bytes JSON). rev = số bản web đang có (web cũ không gửi ⇒ None)
    ⇒ trả {rev, hist: các mục đổi từ bản đó}; rev lạ / server vừa bật lại ⇒ trả hết. Bản chung giữ trong RAM + file trên máy ⇒ trả NGAY;
    Gist đọc lại ở nền, tối đa 1 lần / phút (trước 2026-12-23 chờ GitHub rồi mới trả ⇒ mạng chậm là web hiện lịch sử cũ)."""
    cfg = _gist_cfg()
    if not cfg:
        raise RuntimeError('Server chưa có token / Gist (chạy tunnel.py 1 lần)')
    with _hist_lock:
        if _hist['data'] is None:
            try:
                with open(HIST_LOCAL, encoding='utf-8') as f:
                    _hist['data'] = json.load(f)
            except (OSError, ValueError):   # máy chưa có bản lưu ⇒ lần đầu phải chờ Gist
                _hist['data'] = _hist_pull(cfg)
                _hist['pulled'] = time.time()
                _hist_save()
        if time.time() - _hist['pulled'] > 60:
            _hist['pulled'] = time.time()
            threading.Thread(target=_hist_pull_bg, args=(cfg,), daemon=True).start()
        changed = _hist_merge(_hist['data'], remote)
        if changed:
            _hist_save()
        out = _hist['data']
        if rev is not None:
            boot, _, n = rev.partition('.')
            if boot == _hist['boot'] and n.isdigit():
                out = {k: out[k] for k, r in _hist['kr'].items() if r > int(n)}
            out = {'rev': f"{_hist['boot']}.{_hist['rev']}", 'hist': out}
        out = json.dumps(out, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if changed:
        _hist_later(HIST_PUSH)
    return out


def handle_post(h, path, qs):
    """POST của mode media. Trả True nếu đã trả lời. Web gửi Content-Type text/plain ⇒ không có preflight CORS."""
    if path == '/media/lens/sub':  # phụ đề trực tiếp: ảnh dải đáy khung hình ⇒ Lens đọc + dịch (lens_mode.sub_text)
        import lens_mode
        return lens_mode.handle_sub(h)
    if path == '/media/sub/ctx':   # web đọc trước (media.js mAheadSub): dịch cả đoạn thoại theo ngữ cảnh
        sub_ctx(h)
        return True
    if path.startswith('/media/sub/live/'):
        sub_live_save(h, path.rsplit('/', 1)[-1])
        return True
    if path == '/media/fx':   # SubViet trong khung /media/frame: subtitlecat + dịch (GM_xmlhttpRequest giả)
        fx(h, qs, post=True)
        return True
    if path == '/media/tr':   # web nhờ dịch tên đang hiện: mảng chữ ⇒ {chữ gốc: tiếng Việt} (tr_vi.names)
        import tr_vi
        try:
            n = int(h.headers.get('Content-Length') or 0)
            a = json.loads(h.rfile.read(n)) if 0 < n < 100_000 else []
            _json(h, tr_vi.names([str(x)[:500] for x in a[:60]]))
        except (ValueError, TypeError) as e:
            _json(h, {'error': str(e)}, 400)
        return True
    if path != '/media/hist':
        return False
    try:
        n = int(h.headers.get('Content-Length') or 0)
        if n > 5_000_000:
            raise ValueError('quá lớn')
        remote = json.loads(h.rfile.read(n) or b'{}') if n else {}
        if not isinstance(remote, dict):
            raise ValueError('không phải object')
    except ValueError as e:
        _json(h, {'error': f'Dữ liệu lịch sử lỗi: {e}'}, 400)
        return True
    try:
        _send(h, 200, hist_sync(remote, (qs.get('rev') or [None])[0]), extra={'Cache-Control': 'no-store'})
    except Exception as e:
        print(f'[hist] lỗi: {e}')
        _json(h, {'error': str(e)}, 502)
    return True


# ---------------------------------------------------------------- lưu phụ đề trực tiếp (2026-12-12)
# Web xem phim chưa có phụ đề làm sẵn ⇒ dịch trực tiếp (Lens) ⇒ cứ ~20s / dừng / rời trang gửi các câu đã hiện xong
# {segs: [{start, end, zh, en, vi, y}], cover: [[từ, tới], ...] đoạn đã chạy dịch liên tục, dur} ⇒ gộp vào
# Media/sub/<id>.json (live: true) + ghi lại <id>.vtt. Dòng "NOTE live dur=.. cover=a-b;c-d" trong vtt cho web biết
# đoạn nào đã có ⇒ lần sau đoạn đó dùng file (khớp giờ, khỏi gọi Lens), đoạn chưa xem mới dịch trực tiếp.
# File do video_sub.py làm (OCR cả phim, không có live) ⇒ không đụng tới.
_sub_lock = threading.Lock()


def _ts(t):
    h, t = divmod(max(0.0, t), 3600)
    m, s = divmod(t, 60)
    return f'{int(h):02d}:{int(m):02d}:{s:06.3f}'


def _union(rs):
    out = []
    for a, b in sorted(rs):
        if out and a <= out[-1][1] + 1.0:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def sub_ctx(h):
    """POST {lines: [{zh, en}], prev: [{zh, en}]} ⇒ {vi: [...]}: dịch theo ngữ cảnh (gweb.translate_ctx). Đoạn lẫn câu chỉ có tiếng Anh
    ⇒ mỗi câu lấy chữ Trung, thiếu thì chữ Anh; Google tự nhận tiếng (auto) khi đoạn lẫn 2 thứ."""
    import gweb
    try:
        n = int(h.headers.get('Content-Length') or 0)
        if not 0 < n <= 200_000:
            raise ValueError('rỗng / quá lớn')
        b = json.loads(h.rfile.read(n))
        pick = lambda xs, k: [str(x.get('zh') or x.get('en') or '')[:300] for x in xs[-k:]]
        lines, prev = pick(b.get('lines') or [], 60), pick(b.get('prev') or [], 8)
        zh = [bool(x.get('zh')) for x in (b.get('lines') or []) + (b.get('prev') or [])]
        sl = 'zh-CN' if all(zh) else 'auto' if any(zh) else 'en'
        _send(h, 200, json.dumps({'vi': gweb.translate_ctx(lines, sl, prev)}, ensure_ascii=False).encode('utf-8'),
              extra={'Cache-Control': 'no-store'})
    except Exception as e:
        print(f'[sub ctx] lỗi: {e}')
        _json(h, {'error': str(e)}, 502)


_SUB_HAN = re.compile(r'[\u3400-\u9fff]')
_SUB_PUNCT = re.compile(r'[\W_]+')


def sub_clean(segs):
    """Bỏ chữ rác (logo trang, mẩu chữ) + gộp câu liền nhau thật ra là 1 câu bị đọc lệch vài chữ. segs đã xếp theo giờ."""
    out = []
    for s in segs:
        zh, en = s.get('zh') or '', s.get('en') or ''
        if not _SUB_HAN.search(zh):
            # chỉ có chữ Latin: bỏ tên trang ("IA moo.is") rồi còn < 2 chữ cái ⇒ rác
            if re.search(r'\b[\w-]+\.[a-z]{2,4}\b', en, re.I) and len(re.findall(r'[A-Za-z]{2,}', re.sub(r'\S+\.[A-Za-z]{2,4}\b', '', en))) < 2:
                continue
            if len(re.findall(r'[A-Za-z]', en)) < 2:
                continue
        p = out[-1] if out else None
        if p and s['start'] - p['end'] < 0.6:
            a, b = (_SUB_PUNCT.sub('', x.get('zh') or x.get('en') or '').lower() for x in (p, s))
            if a == b or (min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.75):
                # giữ bản hiện lâu hơn (đọc đúng thường ổn định, đọc lệch chỉ thoáng qua)
                keep = s if s['end'] - s['start'] > p['end'] - p['start'] else p
                out[-1] = {**keep, 'start': p['start'], 'end': max(p['end'], s['end'])}
                continue
        out.append(s)
    return out


def sub_live_save(h, iid):
    if not re.fullmatch(r'[0-9A-Za-z_-]{1,64}', iid):
        _json(h, {'error': 'id'}, 400)
        return
    try:
        n = int(h.headers.get('Content-Length') or 0)
        if not 0 < n <= 1_000_000:
            raise ValueError('rỗng / quá lớn')
        body = json.loads(h.rfile.read(n))
        segs = [{'start': round(float(s['start']), 2), 'end': round(float(s['end']), 2),
                 'zh': str(s.get('zh') or '')[:300], 'en': str(s.get('en') or '')[:300], 'vi': str(s['vi'])[:400],
                 'y': float(s['y']) if s.get('y') is not None else None}
                for s in body.get('segs') or [] if s.get('vi') and float(s['end']) > float(s['start'])]
        cover = [[round(float(a), 2), round(float(b), 2)] for a, b in body.get('cover') or [] if float(b) > float(a)]
        dur = float(body.get('dur') or 0)
    except (ValueError, KeyError, TypeError) as e:
        _json(h, {'error': f'dữ liệu lỗi: {e}'}, 400)
        return
    r = sub_merge(iid, segs, cover, dur)
    _json(h, {'ok': False, 'skip': 'đã có phụ đề làm sẵn'} if r is None else {'ok': True, 'n': len(r['segs']), 'cover': r['cover']})


def sub_merge(iid, segs, cover, dur):
    """Gộp câu mới (đoạn `cover` đã dịch xong) vào Media/sub/<id>.json + ghi lại .vtt. Dùng chung cho web dịch trực tiếp
    và dịch trước chạy ngầm (sub_ahead.py). File làm sẵn (không live) ⇒ None, không đụng."""
    d_ = os.path.join(MEDIA_DIR, 'sub')
    jp, vp = os.path.join(d_, iid + '.json'), os.path.join(d_, iid + '.vtt')
    with _sub_lock:
        d = {}
        if os.path.exists(jp):
            try:
                with open(jp, encoding='utf-8') as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = {}
            if d and not d.get('live'):
                return None
        # câu cũ nằm trong đoạn vừa xem lại ⇒ thay bằng câu mới
        inside = lambda s: any(a - 0.3 <= s['start'] <= b + 0.3 for a, b in cover)
        allsegs = sorted([s for s in d.get('segs', []) if not inside(s)] + segs, key=lambda s: s['start'])
        allsegs = sub_clean(allsegs)
        for a, b in zip(allsegs, allsegs[1:]):  # chồng giờ (2 lần xem lệch nhau) ⇒ cắt câu trước
            if a['end'] > b['start']:
                a['end'] = max(a['start'] + 0.1, b['start'])
        cov = _union([list(x) for x in d.get('cover', [])] + cover)
        # câu kéo dài ra ngoài đoạn đã dịch (câu cuối trước khi tua / tắt) ⇒ cắt tại mép đoạn: ngoài đoạn web dịch trực tiếp,
        # để nguyên sẽ chồng câu
        for s in allsegs:
            for a, b in cov:
                if a - 0.3 <= s['start'] <= b:
                    s['end'] = max(s['start'] + 0.1, min(s['end'], b + 0.5))
                    break
        _, it = find_item(iid)
        d = {'id': iid, 'title': (it or {}).get('title') or d.get('title'), 'live': True,
             'dur': max(dur, float(d.get('dur') or 0)), 'cover': cov, 'made': int(time.time()), 'segs': allsegs}
        os.makedirs(d_, exist_ok=True)
        with open(jp + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=0)
        os.replace(jp + '.tmp', jp)
        lines = ['WEBVTT', '', 'NOTE live dur=%.2f cover=%s' % (d['dur'], ';'.join('%.2f-%.2f' % (a, b) for a, b in cov)), '']
        for k, s in enumerate(allsegs, 1):
            pos = f' line:{max(0, min(95, s["y"] * 100)):.1f}% align:center' if s.get('y') is not None else ''
            lines += [str(k), f'{_ts(s["start"])} --> {_ts(s["end"])}{pos}', s['vi'], '']
        with open(vp + '.tmp', 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        os.replace(vp + '.tmp', vp)
    return d


_cats = {}


RESOLVED = {}   # id ⇒ (giờ, link mới) — dịch trước phụ đề (sub_ahead) dùng lại link web vừa lấy, khỏi resolve lại (~5s)


def _resolve(h, iid):
    kind, it = find_item(iid)
    ad = it and adapter(it['src'])
    if not ad or not hasattr(ad, 'resolve'):
        _json(h, {'error': 'Nguồn không hỗ trợ lấy lại link'}, 404)
        return
    try:
        r = ad.resolve(it)
    except Exception as e:
        print(f'[media] resolve {it["src"]} lỗi: {e}')
        r = None
    if (not r or not r.get('media')) and it.get('media2'):
        # Không lấy lại được link chính (viet69 2026-12-17: player googlevideo báo "Movie id is not valid") ⇒ dùng
        # link phụ server 2 (cd-vs HLS, không hết hạn); dòng ghi lại vẫn giữ media2 nên lần sau còn dùng được
        print(f'[media] resolve {it["src"]} {iid}: link chính chết ⇒ dùng media2')
        r = {'media': it['media2'], 'kind': it.get('kind2') or 'mp4'}
    if not r or not r.get('media'):
        _json(h, {'error': 'Không lấy được link mới'}, 502)
        return
    # Ghi lại vào danh mục (append 1 dòng, web lần sau thấy link mới)
    line = dict(it, media=r['media'], kind=r.get('kind') or it.get('kind'))
    if r.get('emb'):  # pornavhd: link trang player vừa tìm được ⇒ lần sau resolve bằng requests (A10 không có Playwright)
        line['emb'] = r['emb']
    RESOLVED[iid] = (time.time(), r['media'])
    path = os.path.join(MEDIA_DIR, kind, f'{it["src"]}.jsonl')
    try:
        st0 = os.stat(path)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(line, ensure_ascii=False) + '\n')
        _patch_after_append(kind, path, (st0.st_mtime, st0.st_size), line)
    except OSError as e:
        print(f'[media] Không ghi được link mới: {e}')
    _json(h, {'media': line['media'], 'kind': line['kind']})


def _patch_after_append(kind, path, before, line):
    """Dòng vừa ghi chỉ đổi link của 1 mục ⇒ sửa thẳng vị trí trong RAM + chữ ký file, KHỎI để refresh() đọc lại cả danh mục.
    Đo 2026-12-14: đọc lại ~40k video trên A10 mất 14–16s ⇒ mỗi lần mở video có hạn, request kế tiếp (/media/item,
    /media/list) đứng 15s, ETag danh sách cũng đổi ⇒ máy xem tải lại cả danh sách. Chỉ làm khi danh sách gọn (_slim) không
    chứa link (mục expire) và file chưa bị ai đổi trước đó (chữ ký cũ khớp) — không thì để refresh() đọc lại như cũ."""
    k = KINDS[kind]
    if kind != 'video' or not line.get('expire'):
        return
    with k.lock:
        sig = list(k.sig or ())
        for i, (f, m, s) in enumerate(sig):
            if f == path and (m, s) == before:
                st = os.stat(path)
                sig[i] = (f, st.st_mtime, st.st_size)
                k.loc[line['id']] = i * _OFF + before[1]   # dòng mới nằm ngay sau cuối file cũ
                k.sig = tuple(sig)
                return


# Trình phát nhúng (javcc ⇒ x.videplay.us + xxx.streamplay.win, 2026-12-24): trang của họ mở cửa sổ quảng cáo khi bấm (script popunder bn.js
# + đoạn mã rối window.open '_blank') và chặn iframe có sandbox (nhúng PDF ẩn; sandbox chặn plugin ⇒ chuyển /blocked = 404).
# ⇒ server tải trang, chỉ giữ script của videplay.us + script inline có jwplayer (khoá jw, giải mã link, màn chờ), bỏ quảng
# cáo / thống kê / dò sandbox; tắt window.open.
# Khung là sandbox KHÔNG allow-same-origin (như khung lướt web /media/px): script trang lạ không đọc được dữ liệu app, và chỉ
# cầm mã t (web_mode.px_token) chứ không cầm mã khoá chính. Origin "null" ⇒ m3u8 + mọi request của SubViet đi qua /media/fx.
# SubViet (file _sub ở gốc repo — userscript Tampermonkey của anh Thai): server chèn kèm hàm GM_* giả ⇒ phụ đề Việt mặc định
# (subtitlecat ⇒ dịch Google). Lưu cài đặt / bản dịch: khung hỏi trang cha (media.js mFrameStore) qua postMessage.
FRAME_HOSTS = ('videplay.us', 'streamplay.win')
FRAME_SRC = {'videplay.us': 'javcc', 'streamplay.win': 'javcc'}
# jwplayer8.js (không defer) chứa bộ dò DevTools (F12 ⇒ black.html) + dò sandbox lần 2 (⇒ /blocked = 404 của họ), nhưng
# script giải mã inline gọi jwplayer() / EncpJS ngay lúc đọc trang (assets/jwplayer.js lại defer) ⇒ nhiều khả năng file này
# cũng định nghĩa chúng ⇒ GIỮ, và làm mù bộ dò sandbox: navigator.plugins = undefined (bỏ mẹo nhúng PDF), document.domain
# đọc ra tên host / gán không lỗi (bỏ mẹo "sandbox" trong thông báo lỗi + domain rỗng).
FRAME_JUNK_JS = set()
# x=1 (media.js mFrameSrc): khung ẩn chỉ để lấy link m3u8 đã giải mã ⇒ gửi {lcsrc} cho trang cha, trang cha phát bằng
# trình phát của app (phụ đề Việt / đọc to / lưu chỗ xem như phim khác). Không chèn SubViet.
# 2026-12-25: trang giấu hàm giải mã ply() vào trong hàm khác ⇒ không gọi thẳng được. Bắt link lúc trang gọi jwplayer().setup()
# (không phụ thuộc tên hàm); bọc ở pha capture của window ⇒ chạy trước listener DOMContentLoaded của trang.
_FRAME_REPORT = r"""<script>(function(){var sent=0;
function snd(u){if(!sent&&typeof u==='string'&&/^https?:\/\//.test(u)){sent=1;parent.postMessage({lcsrc:u},'*')}}
function find(c){var l=[].concat(c&&c.playlist||[],c||[]);l.forEach(function(p){if(!p||typeof p!=='object')return;
[].concat(p.sources||[],p).forEach(function(s){snd(s&&s.file)})})}
function wrap(){var J=window.jwplayer;if(typeof J!=='function'||J.__lc)return;
window.jwplayer=new Proxy(J,{get:function(t,k){return k==='__lc'?1:t[k]},apply:function(t,me,a){var p=t.apply(me,a);
if(p&&p.setup&&!p.__lcs){var s=p.setup;try{p.__lcs=1;p.setup=function(c){find(c);return s.apply(this,arguments)}}catch(e){}}return p}})}
wrap();window.addEventListener('DOMContentLoaded',wrap,true)})();</script>"""
SUBVIET_FILE = os.path.join(BASE_DIR, '_sub')
# POST /media/fx chỉ tới các host SubViet khai @connect (GET thì như /media/pxa: host công khai nào cũng được)
FX_POST_HOSTS = ('subtitlecat.com', 'translate.googleapis.com', 'translate-pa.googleapis.com', 'translate.google.com',
                 'simplytranslate.org', 'api.mymemory.translated.net')
_FRAME_JS = r"""<script>(function(){
var B=location.href.replace(/\/media\/frame\?.*$/,''),T=%(t)s,FX=B+'/media/fx?t='+T;
window.open=function(){return null};
try{Object.defineProperty(navigator,'plugins',{get:function(){return undefined},configurable:true})}catch(e){}
try{Object.defineProperty(Document.prototype,'domain',{get:function(){return location.hostname},set:function(){},configurable:true})}catch(e){}
function P(u){try{var a=new URL(u,document.baseURI);if(a.href.indexOf(B+'/')!==0&&/\.m3u8$/i.test(a.pathname))
return FX+'&u='+encodeURIComponent(a.href)}catch(e){}return u}
var o=XMLHttpRequest.prototype.open;XMLHttpRequest.prototype.open=function(m,u){arguments[1]=P(String(u));return o.apply(this,arguments)};
if(window.fetch){var f=window.fetch;window.fetch=function(u,i){return f.call(this,typeof u==='string'?P(u):u,i)}}
/* GM_* cho SubViet */
var MEM={},PRE='sv:';
function up(k,v){try{parent.postMessage({svset:[k,v]},'*')}catch(e){}}
window.GM_getValue=function(k,d){return Object.prototype.hasOwnProperty.call(MEM,k)?MEM[k]:d};
window.GM_setValue=function(k,v){MEM[k]=v;up(k,v)};
window.GM_deleteValue=function(k){delete MEM[k];up(k,null)};
window.GM_addStyle=function(c){var s=document.createElement('style');s.textContent=c;(document.head||document.documentElement).appendChild(s);return s};
window.GM_xmlhttpRequest=function(q){var C=window.AbortController?new AbortController():null,done=0,
to=q.timeout?setTimeout(function(){done=1;C&&C.abort();q.ontimeout&&q.ontimeout({})},q.timeout):0;
fetch(FX,{method:'POST',headers:{'Content-Type':'text/plain'},signal:C&&C.signal,
body:JSON.stringify({m:q.method||'GET',u:q.url,h:q.headers||{},d:q.data==null?null:String(q.data)})})
.then(function(r){var st=+(r.headers.get('X-Fx-Status')||r.status),fu=r.headers.get('X-Fx-Url')||q.url;
return r.arrayBuffer().then(function(ab){if(done)return;done=1;clearTimeout(to);var tx='';try{tx=new TextDecoder().decode(ab)}catch(e){}
var rs=q.responseType==='arraybuffer'?ab:q.responseType==='blob'?new Blob([ab]):q.responseType==='json'?(function(){try{return JSON.parse(tx)}catch(e){return null}})():tx;
q.onload&&q.onload({status:st,statusText:'',readyState:4,responseText:tx,response:rs,finalUrl:fu,responseHeaders:''})})})
.catch(function(e){if(done)return;done=1;clearTimeout(to);q.onerror&&q.onerror({error:String(e)})});
return{abort:function(){done=1;C&&C.abort()}}};
/* chạy SubViet sau khi trang cha gửi dữ liệu đã lưu (tối đa 1,5s) */
var go=0;window.__svRun=function(){};function run(){if(go)return;go=1;window.__svGo=1;window.__svRun()}
addEventListener('message',function(e){var d=e.data;if(e.source!==parent||!d||!d.svdata)return;
for(var k in d.svdata)MEM[k]=d.svdata[k];run()});
try{parent.postMessage({svget:1},'*')}catch(e){}setTimeout(run,1500);
})();</script>
<style>#ad_container,#banner-wrap,.ad_mobile{display:none!important}</style>"""


def _frame_host(url):
    host = urlparse(url).hostname or ''
    return next((d for d in FRAME_HOSTS if host == d or host.endswith('.' + d)), None)


def _subviet():
    """SubViet bọc trong __svRun (chạy khi có dữ liệu đã lưu). Không có file ⇒ ''."""
    try:
        with open(SUBVIET_FILE, encoding='utf-8') as f:
            js = f.read()
    except OSError:
        return ''
    js = js.replace('</script', '<\\/script')
    # trang cha trả lời trước khi tới script này (parser nhường luồng) ⇒ __svGo đã bật ⇒ chạy luôn
    return f'<script>window.__svRun=function(){{window.__svRun=function(){{}};\n{js}\n}};if(window.__svGo)window.__svRun();</script>'


def _gcm_atob(js):
    """Giải khối AES-GCM có khoá / iv / dữ liệu ghi sẵn bằng atob("...") trong js. Không có khối đó ⇒ ''."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    v = [re.search(r'\b(?:%s)\s*=[^;]*?\batob\("([^"]+)"\)' % n, js) for n in ('k|keyBytes', 'iv', 'ct')]
    if not all(v):
        return ''
    k, iv, ct = (base64.b64decode(m.group(1)) for m in v)
    return AESGCM(k).decrypt(iv, ct, None).decode('utf-8')


def _frame_sealed(html):
    """streamplay.win (2026-12-25): đoạn dựng jwplayer mã hoá AES-GCM 2 lớp (lớp ngoài = script, lớp trong = link m3u8).
    Giải ở server vì crypto.subtle của trình duyệt chỉ có trên https / localhost (mở http://100.x là không có).
    Trả (script gốc cần thay, script đã giải với link ghi thẳng, link) hoặc None."""
    for m in re.finditer(r'<script\b[^>]*>(.*?)</script\s*>', html, re.S | re.I):
        if 'AES-GCM' not in m.group(1):
            continue
        try:
            js = _gcm_atob(m.group(1))
            link = _gcm_atob(js)
        except Exception as e:   # trang đổi cách mã hoá / máy thiếu cryptography
            print(f'[media] khung phát: không giải được link: {e!r}')
            return None
        if re.match(r'https?://', link):
            js = re.sub(r'var k\s*=\s*await.*?var url\s*=[^;]*;', lambda _: f'var url = {json.dumps(link)};', js, count=1, flags=re.S)
            return m.group(0), "<script>document.addEventListener('DOMContentLoaded',function(){" + js.replace('</script', '<\\/script') + '});</script>', link
    return None


def _frame_clean(html, url, tok='', resolve=False):
    def keep(m):
        attrs, body = m.group(1), m.group(2)
        src = re.search(r'\bsrc\s*=\s*["\']?([^"\'\s>]+)', attrs)
        if src:
            u = urljoin(url, src.group(1))
            return m.group(0) if _frame_host(u) and urlparse(u).path.rsplit('/', 1)[-1] not in FRAME_JUNK_JS else ''
        return m.group(0) if 'jwplayer' in body and not re.search(r'\.open\(|_blank', body) else ''
    html = re.sub(r'<script\b([^>]*)>(.*?)</script\s*>', keep, html, flags=re.S | re.I)
    html = re.sub(r'<noscript\b.*?</noscript\s*>', '', html, flags=re.S | re.I)
    head = f'<base href="{url.replace(chr(34), "%22")}">' + _FRAME_JS % {'t': json.dumps(tok)}
    html = re.sub(r'<head[^>]*>', lambda m: m.group(0) + head, html, count=1, flags=re.I)
    sv = _FRAME_REPORT if resolve else _subviet()
    return re.sub(r'</body\s*>', lambda m: sv + m.group(0), html, count=1, flags=re.I) if re.search(r'</body\s*>', html, re.I) \
        else html + sv


def _fx_m3u8(text, base, fx):
    """Playlist qua /media/fx: playlist con (.m3u8) lại qua fx, segment / key để link tuyệt đối (CDN tải thẳng)."""
    def one(u):
        u = urljoin(base, u)
        return fx + quote(u, safe='') if urlparse(u).path.lower().endswith('.m3u8') else u
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith('#'):
            out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{one(m.group(1))}"', line))
        else:
            out.append(one(s) if s else line)
    return '\n'.join(out) + '\n'


def fx(h, qs, post=False):
    """Khung /media/frame nhờ tải hộ (origin null ⇒ không tự gọi được trang khác vì CORS).
    GET ?u= : m3u8 (viết lại link) / file bất kỳ ở host công khai. POST (text/plain JSON {m,u,h,d}): request của SubViet."""
    import web_mode
    tok = web_mode.px_token()
    if post:
        try:
            n = int(h.headers.get('Content-Length') or 0)
            j = json.loads(h.rfile.read(n)) if 0 < n < 2_000_000 else {}
            meth, url = str(j.get('m') or 'GET').upper(), str(j.get('u') or '')
            hdr = {str(k): str(v) for k, v in (j.get('h') or {}).items() if str(k).lower() not in ('host', 'cookie', 'content-length')}
            data = j.get('d')
        except (ValueError, TypeError, AttributeError):
            return _send(h, 400, b'bad json', 'text/plain')
        host = urlparse(url).hostname or ''
        if meth not in ('GET', 'POST') or (meth == 'POST' and not any(host == d or host.endswith('.' + d) for d in FX_POST_HOSTS)):
            return _send(h, 400, b'not allowed', 'text/plain')
    else:
        meth, url, hdr, data = 'GET', qs.get('u', [''])[0], {}, None
    if not _public_host(url):
        return _send(h, 400, b'bad url', 'text/plain')
    hdr.setdefault('User-Agent', UA)
    try:
        r = _session().request(meth, url, headers=hdr, data=data.encode('utf-8') if isinstance(data, str) else None,
                               timeout=(10, 30), allow_redirects=True)
    except requests.RequestException as e:
        return _send(h, 502, str(e)[:200].encode('utf-8'), 'text/plain; charset=utf-8')
    ct = r.headers.get('Content-Type', 'application/octet-stream')
    ex = {'X-Fx-Status': str(r.status_code), 'X-Fx-Url': r.url, 'Access-Control-Expose-Headers': 'X-Fx-Status, X-Fx-Url',
          'Cache-Control': 'no-store'}
    body = r.content
    if not post and (body[:7] == b'#EXTM3U' or 'mpegurl' in ct.lower()):
        body = _fx_m3u8(r.text, r.url, f'/media/fx?t={tok}&u=').encode('utf-8')
        ct = 'application/vnd.apple.mpegurl'
    _send(h, 200 if post else r.status_code, body, ct, ex)


def _frame(h, url, resolve=False):
    import web_mode
    if not _frame_host(url) or not _public_host(url):
        _send(h, 400, b'bad url', 'text/plain')
        return
    try:
        # máy chủ videplay.us có lúc 31–36s mới trả trang (đo 2026-12-25) ⇒ chờ 60s; media.js mFrameSrc phải chờ lâu hơn số này
        r = _session().get(url, headers=src_headers(FRAME_SRC[_frame_host(url)], url), timeout=(10, 60))
    except requests.RequestException as e:
        _send(h, 502, str(e)[:200].encode('utf-8'), 'text/plain; charset=utf-8')
        return
    if r.status_code != 200 or not _frame_host(r.url):
        _send(h, 502, f'HTTP {r.status_code}'.encode(), 'text/plain')
        return
    r.encoding = r.encoding or 'utf-8'
    html, sealed = r.text, _frame_sealed(r.text)
    if sealed and resolve:   # đã có link ⇒ khỏi nạp jwplayer, báo thẳng cho trang cha
        link = json.dumps(sealed[2]).replace('<', '\\u003c')
        _send(h, 200, f'<script>parent.postMessage({{lcsrc:{link}}},"*")</script>'.encode('utf-8'), 'text/html; charset=utf-8',
              {'Cache-Control': 'no-cache'})
        return
    if sealed:
        html = html.replace(sealed[0], sealed[1], 1)
    _send(h, 200, _frame_clean(html, r.url, web_mode.px_token(), resolve).encode('utf-8'), 'text/html; charset=utf-8', {'Cache-Control': 'no-cache'})


def _proxy(h, src, url, seg='', key='', hlsjs=False):
    if not url or not _public_src(src, url):
        _send(h, 400, b'bad url', 'text/plain')
        return
    # e-hentai: file bộ lưu link TRANG ảnh (không hết hạn) ⇒ adapter mở trang lấy link ảnh thật (nhớ RAM + lấy trước trang kế)
    orig = url
    ad0 = adapter(src)
    if ad0 is not None and hasattr(ad0, 'media_url'):
        try:
            url = ad0.media_url(url, MEDIA_DIR) or url
        except Exception as e:
            print(f'[media] media_url({src}) lỗi: {e}')
        if url == orig and hasattr(ad0, 'is_page') and ad0.is_page(orig):
            # không lấy được link ảnh (bị chặn IP / mạng) ⇒ báo lỗi luôn, đừng tải trang HTML rồi thử lại (thêm request khi đang bị chặn)
            _send(h, 502, b'resolve failed', 'text/plain')
            return
        if url != orig and not _public_host(url):
            _send(h, 400, b'bad url', 'text/plain')
            return
    hdr = src_headers(src, url)
    rng = h.headers.get('Range')
    if seg:  # đoạn byte của segment BYTERANGE (rewrite_m3u8) ⇒ lấy đúng đoạn đó, trả như 1 file .ts trọn vẹn
        if not re.fullmatch(r'\d+-\d+', seg):
            _send(h, 400, b'bad range', 'text/plain')
            return
        hdr['Range'] = 'bytes=' + seg
    elif rng:
        hdr['Range'] = rng
    hdr.setdefault('Accept-Encoding', 'identity')  # không nén ⇒ Content-Length / Range chuyển nguyên cho trình duyệt
    try:
        r = _session().get(url, headers=hdr, stream=True, timeout=(10, 30), allow_redirects=True)
    except requests.RequestException as e:
        print(f'[media] proxy lỗi {url[:80]}: {e}')
        r = None
    # Link ảnh hết hạn (e-hentai: keystamp H@H ⇒ 403; link ảnh gốc /om/ ⇒ 200 nhưng trang HTML "Invalid request")
    # ⇒ adapter nguồn lấy link mới từ link gốc (refresh_url) rồi thử lại 1 lần
    ad = adapter(src)
    can = ad is not None and hasattr(ad, 'refresh_url')
    if r is None or r.status_code in (403, 404, 410) or \
            (can and r.status_code == 200 and 'text/html' in r.headers.get('Content-Type', '').lower()):
        new = None
        if can:
            try:
                new = ad.refresh_url(orig, MEDIA_DIR)
            except Exception as e:
                print(f'[media] refresh_url({src}) lỗi: {e}')
        if new and new != url and _public_host(new):
            if r is not None:
                r.close()
            hdr.update(src_headers(src, new))
            try:
                r = _session().get(new, headers=hdr, stream=True, timeout=(10, 30), allow_redirects=True)
            except requests.RequestException as e:
                print(f'[media] proxy lỗi {new[:80]}: {e}')
                r = None
    if r is None:
        _send(h, 502, b'upstream error', 'text/plain')
        return
    # Ảnh mã hoá (huangguoai: pic.jshdwz.cn AES) ⇒ đọc trọn, giải mã rồi mới gửi (poster trang xem đi qua /m)
    img_host = getattr(ad0, 'IMG_HOST', '') if ad0 is not None and hasattr(ad0, 'decode_image') else ''
    if img_host and r.status_code == 200 and not seg and r.url.startswith(img_host):
        try:
            data = _decode_image(src, r.url, r.content)
        finally:
            r.close()
        _send(h, 200, data, 'image/jpeg' if data[:3] == b'\xff\xd8\xff' else 'application/octet-stream',
              {'Cache-Control': 'public, max-age=86400'})
        return
    try:
        ctype = r.headers.get('Content-Type', 'application/octet-stream')
        low = urlparse(r.url).path.lower()
        is_m3u8 = 'mpegurl' in ctype.lower() or low.endswith(('.m3u8', '.m3u'))
        if not is_m3u8 and r.status_code == 200 and int(r.headers.get('Content-Length') or 0) < 2_000_000 \
                and not r.headers.get('Content-Encoding') \
                and ('text' in ctype or 'octet' in ctype or low.endswith('.txt')):
            # Vài nguồn trả playlist với đuôi lạ (.txt) / Content-Type sai ⇒ nhìn nội dung
            head = r.raw.read(7)
            if head == b'#EXTM3U':
                is_m3u8 = True
                text = (head + r.raw.read()).decode('utf-8', 'replace')
            elif src == 'pornavhd':
                _stream_png_ts(h, r, head)
                return
            else:
                _stream(h, r, prefix=head)
                return
        elif is_m3u8:
            text = r.content.decode('utf-8', 'replace')
        if is_m3u8:
            if r.status_code >= 400:
                _send(h, r.status_code, b'', 'text/plain')
                return
            # DIRECT_HLS = True: luôn tải thẳng; 'hlsjs': chỉ khi player là hls.js (vplayer gửi d=1) — HLS gốc (iPhone cũ)
            # không phát được segment PNG giả + BYTERANGE (hentaivs) ⇒ vẫn đi qua proxy như cũ
            # 'hlsjs-seg': như 'hlsjs' nhưng chỉ segment đi thẳng (playlist ở host không CORS) — xem rewrite_m3u8
            dh = getattr(ad0, 'DIRECT_HLS', False)
            direct = dh is True or (dh == 'hlsjs' and hlsjs) or ('seg' if dh == 'hlsjs-seg' and hlsjs else False)
            body = rewrite_m3u8(text, r.url, src, key, direct).encode('utf-8')
            _send(h, 200, body, 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
            return
        if src == 'pornavhd' and r.status_code == 200:
            _stream_png_ts(h, r)
            return
        _stream(h, r, whole=bool(seg))
    finally:
        r.close()


# ---------------------------------------------------------------- ảnh bìa thu nhỏ (anh Thai 2026-12-09: ảnh bìa tải chậm)
# Ảnh bìa gốc 50–300KB (buondua lấy nguyên ảnh đầu bộ) mà thẻ chỉ rộng ~180px; qua tunnel điện thoại thì mỗi byte đi
# nguồn ⇒ điện thoại ⇒ Cloudflare ⇒ trình duyệt. ⇒ thu về WebP rộng THUMB_W (~10–25KB) + lưu đĩa NGOÀI repo (xem lại tức thì,
# đổi link tunnel vẫn còn). Không có Pillow / không đọc được ảnh ⇒ chuyển nguyên ảnh gốc (không lưu). Video (cover twitter
# trỏ mp4) ⇒ 404 ngay, không kéo cả file video về.
THUMB_DIR = os.environ.get('KHO_THUMB_DIR') or os.path.join(os.path.expanduser('~'), '.kho_thumbs')
THUMB_W = 360
THUMB_MAX = 400 * 1024 * 1024   # quá ⇒ xoá ảnh lâu không dùng nhất tới còn 80%
THUMB_SRC_MAX = 15 * 1024 * 1024
_th_gate = threading.Semaphore(3)   # Pillow ăn CPU điện thoại
_th_locks, _th_lk = {}, threading.Lock()
_th_writes = 0
_th_bad = {}            # khoá ảnh bìa ⇒ lúc hỏng gần nhất
THUMB_BAD_TTL = 1800    # hỏng ⇒ 30 phút sau mới thử lại nguồn


def _thumb(h, src, url):
    if not url:
        _send(h, 400, b'bad url', 'text/plain')
        return
    k = hashlib.sha1(f'{src}|{url}'.encode('utf-8')).hexdigest()
    p = os.path.join(THUMB_DIR, k[:2], k + '.webp')
    cache = {'Cache-Control': 'public, max-age=2592000, immutable'}
    # đã có trên đĩa ⇒ trả luôn, khỏi hỏi DNS (_public_src) trước: DNS PC chập chờn (2026-12-24) làm ảnh đã lưu cũng báo 400
    if os.path.exists(p):
        try:
            os.utime(p)
            with open(p, 'rb') as fh:
                return _send(h, 200, fh.read(), 'image/webp', cache)
        except OSError:
            pass
    if not _public_src(src, url):
        _send(h, 400, b'bad url', 'text/plain')
        return
    # vừa hỏng ⇒ báo hỏng ngay, khỏi chờ nguồn ~10s lần nữa (2026-12-12: ảnh bìa huangguoai chết giữ chỗ 10–20s/ảnh)
    if time.time() - _th_bad.get(k, 0) < THUMB_BAD_TTL:
        _send(h, 404, b'no image', 'text/plain', {'Cache-Control': 'max-age=600'})
        return
    with _th_lk:
        lk = _th_locks.setdefault(k, threading.Lock())
    with lk:  # 2 thẻ cùng ảnh bìa ⇒ tải 1 lần
        try:
            if not os.path.exists(p):
                body, ctype = _thumb_make(src, url, p)
                if body is None and ctype == 'neterr':
                    # 2026-12-24: DNS PC chập chờn ⇒ 26/45 avatar diễn viên bị nhớ "hỏng" 30 phút dù nguồn vẫn sống ⇒ lỗi mạng
                    # không nhớ, lần sau thử lại
                    _send(h, 503, b'network error', 'text/plain', {'Cache-Control': 'no-store'})
                    return
                if body is None:
                    if len(_th_bad) > 20000:
                        _th_bad.clear()
                    _th_bad[k] = time.time()
                    _send(h, 404, b'no image', 'text/plain', {'Cache-Control': 'max-age=600'})
                    return
                if ctype:  # không thu nhỏ được ⇒ trả ảnh gốc, không lưu
                    _send(h, 200, body, ctype, {'Cache-Control': 'public, max-age=86400'})
                    return
        finally:
            with _th_lk:
                _th_locks.pop(k, None)
    try:
        os.utime(p)  # đánh dấu vừa dùng (dọn theo mtime)
        with open(p, 'rb') as fh:
            _send(h, 200, fh.read(), 'image/webp', cache)
    except OSError:
        _send(h, 404, b'no image', 'text/plain')


def _decode_image(src, url, data):
    """Nguồn có ảnh mã hoá (adapter.decode_image) ⇒ ảnh thật; không phải / lỗi ⇒ giữ nguyên data."""
    ad = adapter(src)
    if ad is None or not hasattr(ad, 'decode_image'):
        return data
    try:
        return ad.decode_image(url, data) or data
    except Exception as e:
        print(f'[media] decode_image({src}) lỗi: {e}')
        return data


def _thumb_make(src, url, p):
    """Tải + thu nhỏ ⇒ ghi p. Trả (None, None) = không có ảnh; (bytes, ctype) = ảnh gốc không thu nhỏ được; (b'', '') = đã ghi p."""
    global _th_writes
    ad = adapter(src)  # link ảnh cần đổi lúc tải (huangguoai: ảnh bìa /xiao/ ⇒ og:image mới của trang phim)
    if ad is not None and hasattr(ad, 'media_url'):
        try:
            url = ad.media_url(url, MEDIA_DIR) or url
        except Exception as e:
            print(f'[media] media_url({src}) lỗi: {e}')
    try:
        r = _session().get(url, headers=src_headers(src, url), stream=True, timeout=(5, 15), allow_redirects=True)
    except requests.RequestException as e:
        print(f'[media] ảnh bìa lỗi {url[:80]}: {e}')
        return None, 'neterr'   # lỗi mạng / DNS tạm thời ⇒ _thumb không nhớ là ảnh hỏng
    try:
        ctype = r.headers.get('Content-Type', '').lower()
        if r.status_code != 200 or ctype.startswith(('video/', 'text/', 'application/vnd.apple')) \
                or int(r.headers.get('Content-Length') or 0) > THUMB_SRC_MAX:
            return None, None
        data = b''
        for chunk in r.iter_content(CHUNK):
            data += chunk
            if len(data) > THUMB_SRC_MAX:
                return None, None
    finally:
        r.close()
    data = _decode_image(src, url, data)
    try:
        from PIL import Image
        with _th_gate:
            im = Image.open(io.BytesIO(data))
            im.draft('RGB', (THUMB_W * 2, THUMB_W * 6))  # JPEG: giải mã sẵn ở cỡ nhỏ ⇒ nhanh hơn nhiều
            im = im.convert('RGB')                       # GIF động ⇒ khung đầu
            im.thumbnail((THUMB_W, THUMB_W * 3))
            out = io.BytesIO()
            im.save(out, 'WEBP', quality=72, method=0)  # method mặc định 4 chậm ~5× (playbook)
    except Exception as e:
        print(f'[media] không thu nhỏ được ảnh bìa {url[:80]}: {e}')
        return data, ctype or 'application/octet-stream'
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(out.getvalue())
    os.replace(tmp, p)
    _th_writes += 1
    if _th_writes % 200 == 0:
        threading.Thread(target=_thumb_prune, daemon=True).start()
    return b'', ''


def _thumb_prune():
    try:
        fs = []
        for d, _, ns in os.walk(THUMB_DIR):
            for n in ns:
                f = os.path.join(d, n)
                st = os.stat(f)
                fs.append((st.st_mtime, st.st_size, f))
        total = sum(s for _, s, _ in fs)
        if total <= THUMB_MAX:
            return
        for _, s, f in sorted(fs):
            os.remove(f)
            total -= s
            if total <= THUMB_MAX * 0.8:
                break
    except OSError as e:
        print(f'[media] dọn ảnh bìa lỗi: {e}')


def _stream_png_ts(h, r, head=b''):
    """pornavhd: mỗi segment = 1 ảnh PNG nhỏ (hết ở chunk IEND) + MPEG-TS thật ghép sau (giống _strip_png_prefix của
    zzz/Python/pornavhd/download_pornavhd.py) ⇒ cắt phần PNG, trả .ts. Không phải PNG (ảnh bìa, mp4...) ⇒ chuyển nguyên."""
    while len(head) < 65536:
        chunk = r.raw.read(8192)
        if not chunk:
            break
        head += chunk
        if head[:4] != b'\x89PNG' or b'IEND' in head:
            break
    pos = head.find(b'IEND') if head[:4] == b'\x89PNG' else -1
    if pos == -1:
        _stream(h, r, prefix=head)
        return
    head = head[pos + 8:]  # bỏ 'IEND'(4) + CRC(4)
    h.send_response(200)
    h.send_header('Content-Type', 'video/mp2t')
    n = int(r.headers.get('Content-Length') or 0)
    if n:
        h.send_header('Content-Length', str(n - pos - 8))
    h.send_header('Access-Control-Allow-Origin', '*')
    h.send_header('Cache-Control', 'public, max-age=86400')
    h.end_headers()
    if h.command == 'HEAD':
        return
    try:
        h.wfile.write(head)
        for chunk in r.raw.stream(CHUNK, decode_content=False):
            if chunk:
                h.wfile.write(chunk)
    except (ConnectionError, BrokenPipeError, ConnectionResetError, OSError):
        pass


def _stream(h, r, prefix=b'', whole=False):
    # whole: đoạn BYTERANGE đã cắt ⇒ 206 của nguồn thành 200, Content-Type .ts (nguồn ghi image/png)
    h.send_response(200 if whole and r.status_code == 206 else r.status_code)
    for k in ('Content-Type', 'Content-Length', 'Content-Encoding', 'Content-Range', 'Accept-Ranges', 'Last-Modified', 'ETag'):
        if whole and k in ('Content-Range', 'Accept-Ranges'):
            continue
        if whole and k == 'Content-Type':
            h.send_header(k, 'video/mp2t')
        elif r.headers.get(k):
            h.send_header(k, r.headers[k])
    h.send_header('Access-Control-Allow-Origin', '*')
    h.send_header('Access-Control-Expose-Headers', 'Content-Length, Content-Range')
    if r.status_code < 300:
        h.send_header('Cache-Control', 'public, max-age=86400')
    h.end_headers()
    if h.command == 'HEAD':
        return
    try:
        if prefix:
            h.wfile.write(prefix)
        # đã read() phần đầu ⇒ phải read() tiếp: stream() tự đọc lại khung chunked ⇒ lệch dữ liệu (streamplay.win, 2026-12-25)
        for chunk in iter(lambda: r.raw.read(CHUNK, decode_content=False), b'') if prefix else r.raw.stream(CHUNK, decode_content=False):
            if chunk:
                h.wfile.write(chunk)
    except (ConnectionError, BrokenPipeError, ConnectionResetError, OSError):
        pass  # trình duyệt huỷ (tua / đổi video) — bình thường


if __name__ == '__main__':  # start.sh (điện thoại): python media_proxy.py sync — kéo Media mới + đẩy link chưa đẩy
    if sys.argv[1:] == ['sync']:
        r = git_sync()
        print('Media:', 'đã cập nhật' if r.get('ok') else '[!] ' + r.get('err', ''),
              f"— đẩy {r['pushed']} commit link lên GitHub" if r.get('pushed') else '')
    elif sys.argv[1:2] == ['index']:   # _Kind.refresh gọi: index <loại> <file>... ⇒ pickle ra stdout
        sys.stdout.buffer.write(pickle.dumps(_build_index(sys.argv[2], sys.argv[3:]), pickle.HIGHEST_PROTOCOL))
        sys.stdout.flush()
    elif sys.argv[1:2] == ['scan']:
        _scan_main(sys.argv[2])
