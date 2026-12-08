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
    GET /m?s=<nguồn>&u=<url>       ⇒ lấy url với header của nguồn, chuyển Range; m3u8 ⇒ viết lại mọi link con về /m
"""
import gzip
import hashlib
import importlib.util
import ipaddress
import re
import json
import os
import socket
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
def _load_jsonl(path):
    items = {}
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                it = json.loads(line)
            except ValueError:
                continue
            if not it.get('id'):
                continue
            if it.get('_del'):
                items.pop(it['id'], None)
            else:
                items[it['id']] = it
    return items


class _Kind:
    """Gộp mọi <nguồn>.jsonl của 1 loại; đọc lại khi file đổi (mtime/size). Giữ sẵn body gzip + ETag."""

    def __init__(self, kind):
        self.kind, self.sig, self.items, self.body, self.etag = kind, None, {}, b'', ''
        self.lock = threading.Lock()

    def _files(self):
        d = os.path.join(MEDIA_DIR, self.kind)
        if not os.path.isdir(d):
            return []
        return sorted(os.path.join(d, n) for n in os.listdir(d) if n.endswith('.jsonl'))

    def refresh(self):
        files = self._files()
        sig = tuple((f, os.path.getmtime(f), os.path.getsize(f)) for f in files)
        if sig == self.sig:
            return
        with self.lock:
            if sig == self.sig:
                return
            items = {}
            for f in files:
                try:
                    items.update(_load_jsonl(f))
                except OSError as e:
                    print(f'[media] Không đọc được {f}: {e}')
            if self.kind == 'img':
                _fill_vids(items)
            raw = json.dumps(list(items.values()), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            self.items, self.body = items, gzip.compress(raw, 6)
            self.etag = '"' + hashlib.md5(raw).hexdigest() + '"'
            self.sig = sig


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
        if iid in k.items:
            return k.kind, k.items[iid]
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


_tls = threading.local()


def _session():
    s = getattr(_tls, 's', None)
    if s is None:
        s = _tls.s = requests.Session()
        s.mount('https://', requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16))
    return s


def proxy_url(src, url, rng=None, key=''):
    # key: request đến qua tunnel (cổng công khai) ⇒ link con trong m3u8 cũng phải mang mã khoá
    return f'/m?s={quote(src)}&u={quote(url, safe="")}' + (f'&r={rng}' if rng else '') + (f'&k={quote(key)}' if key else '')


def rewrite_m3u8(text, base, src, key=''):
    """Mọi link trong playlist (segment, playlist con, #EXT-X-KEY / MAP / MEDIA URI=) ⇒ /m?s=..&u=<link tuyệt đối>."""
    # #EXT-X-BYTERANGE (hentaivs: segment .png = 8343 byte ảnh PNG giả + MPEG-TS) ⇒ bỏ dòng BYTERANGE, đưa đoạn byte vào
    # link proxy (&r=đầu-cuối): proxy lấy đúng đoạn đó và trả như 1 file .ts thường. HLS gốc của trình duyệt (Chrome mới, Safari
    # iPhone) không phát được kiểu ảnh giả + BYTERANGE (đo 2026-12-07: lỗi MEDIA_ERR 4); hls.js thì được.
    out, br, last_end = [], None, {}
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(line)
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
def _send(h, status, body=b'', ctype='application/json; charset=utf-8', extra=None):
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


def handle(h, path, qs):
    """Trả True nếu là request của mode media (đã trả lời)."""
    if path == '/m':
        _proxy(h, qs.get('s', [''])[0], qs.get('u', [''])[0], qs.get('r', [''])[0],
               qs.get('k', [''])[0] if getattr(h, 'public', False) else '')
        return True
    if not path.startswith('/media/'):
        return False
    if path == '/media/ping':
        for k in KINDS.values():
            k.refresh()
        _json(h, {'ok': True, 'video': len(KINDS['video'].items), 'img': len(KINDS['img'].items)})
    elif path == '/media/list':
        k = KINDS.get(qs.get('kind', ['video'])[0])
        if not k:
            _json(h, {'error': 'kind'}, 400)
            return True
        k.refresh()
        if h.headers.get('If-None-Match') == k.etag:
            _send(h, 304, extra={'ETag': k.etag})
        elif 'gzip' in (h.headers.get('Accept-Encoding') or ''):
            _send(h, 200, k.body, extra={'Content-Encoding': 'gzip', 'ETag': k.etag, 'Cache-Control': 'no-cache'})
        else:
            _send(h, 200, gzip.decompress(k.body), extra={'ETag': k.etag, 'Cache-Control': 'no-cache'})
    elif path.startswith('/media/album/'):
        iid = path.rsplit('/', 1)[-1]
        kind, it = find_item(iid)
        f = it and os.path.join(MEDIA_DIR, 'img', it['src'], f'{iid}.json')
        if not f or not os.path.exists(f):
            _json(h, {'error': 'Không có bộ ảnh'}, 404)
            return True
        with open(f, 'rb') as fh:
            _send(h, 200, fh.read(), extra={'Cache-Control': 'no-cache'})
    elif path == '/media/update':
        _json(h, update_media())
    elif path.startswith('/media/resolve/'):
        _resolve(h, path.rsplit('/', 1)[-1])
    else:
        _json(h, {'error': 'Not found'}, 404)
    return True


# ---------------------------------------------------------------- kéo link mới (nút trên web, 2026-12-08)
# Giống bước đầu của start.sh (điện thoại): fetch thư mục Media từ GitHub ⇒ danh mục tự đọc lại (refresh so mtime),
# KHÔNG tắt server, link tunnel giữ nguyên. Chỉ chạy khi Media là bản sparse checkout riêng start.sh tạo — trên PC
# Media nằm trong repo chính, reset --hard ở đó là xoá mất code đang sửa.
_upd_lock = threading.Lock()


def update_media():
    import subprocess
    repo = os.path.dirname(os.path.abspath(MEDIA_DIR))
    git = lambda *a: subprocess.run(['git', '-C', repo, *a], capture_output=True, text=True, timeout=120)
    try:
        if git('config', '--get', 'core.sparseCheckout').stdout.strip() != 'true':
            return {'ok': False, 'err': 'Server này dùng thư mục Media trên máy (không phải bản kéo từ GitHub) — không cần cập nhật.'}
        if not _upd_lock.acquire(blocking=False):
            return {'ok': False, 'err': 'Đang cập nhật, chờ chút.'}
        try:
            old = git('rev-parse', 'HEAD').stdout.strip()
            for args in (('fetch', '-q', '--depth', '1', 'origin', 'main'), ('reset', '-q', '--hard', 'origin/main'), ('clean', '-qfd')):
                r = git(*args)
                if r.returncode:
                    return {'ok': False, 'err': f'git {args[0]} lỗi: ' + (r.stderr or r.stdout).strip()[:300]}
            new = git('rev-parse', 'HEAD').stdout.strip()
        finally:
            _upd_lock.release()
    except (OSError, subprocess.SubprocessError) as e:
        return {'ok': False, 'err': f'Không chạy được git: {e}'}
    for k in KINDS.values():
        k.refresh()
    print(f'[media] Kéo link mới: {old[:8]} ⇒ {new[:8]}')
    return {'ok': True, 'changed': old != new, 'commit': new[:8],
            'video': len(KINDS['video'].items), 'img': len(KINDS['img'].items)}


_cats = {}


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
    if not r or not r.get('media'):
        _json(h, {'error': 'Không lấy được link mới'}, 502)
        return
    # Ghi lại vào danh mục (append 1 dòng, web lần sau thấy link mới)
    line = dict(it, media=r['media'], kind=r.get('kind') or it.get('kind'))
    try:
        with open(os.path.join(MEDIA_DIR, kind, f'{it["src"]}.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(line, ensure_ascii=False) + '\n')
    except OSError as e:
        print(f'[media] Không ghi được link mới: {e}')
    _json(h, {'media': line['media'], 'kind': line['kind']})


def _proxy(h, src, url, seg='', key=''):
    if not url or not _public_host(url):
        _send(h, 400, b'bad url', 'text/plain')
        return
    # Link hết hạn đã được adapter lấy lại / lấy trước (e-hentai) ⇒ dùng luôn link mới, khỏi thử link cũ đã chết
    ad0 = adapter(src)
    if ad0 is not None and hasattr(ad0, 'cached_url'):
        url = ad0.cached_url(url) or url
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
    # ⇒ adapter nguồn lấy link mới (refresh_url) rồi thử lại 1 lần
    ad = adapter(src)
    can = ad is not None and hasattr(ad, 'refresh_url')
    if r is None or r.status_code in (403, 404, 410) or \
            (can and r.status_code == 200 and 'text/html' in r.headers.get('Content-Type', '').lower()):
        new = None
        if can:
            try:
                new = ad.refresh_url(url, MEDIA_DIR)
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
            body = rewrite_m3u8(text, r.url, src, key).encode('utf-8')
            _send(h, 200, body, 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
            return
        if src == 'pornavhd' and r.status_code == 200:
            _stream_png_ts(h, r)
            return
        _stream(h, r, whole=bool(seg))
    finally:
        r.close()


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
        for chunk in r.raw.stream(CHUNK, decode_content=False):
            if chunk:
                h.wfile.write(chunk)
    except (ConnectionError, BrokenPipeError, ConnectionResetError, OSError):
        pass  # trình duyệt huỷ (tua / đổi video) — bình thường
