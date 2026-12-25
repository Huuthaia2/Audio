#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Server phục vụ trang web đọc truyện tóm tắt
Run: python story_server.py
Sau đó mở: http://localhost:8765
"""

import os
import gzip
import hashlib
import json
import re
import requests
import socketserver
import uuid
import time
import hmac
import secrets
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote, quote
import media_proxy  # mode Video + Hình ảnh (2026-12-07): danh mục link + proxy /m
import kho_update   # điện thoại tự cập nhật code / web / truyện từ GitHub (2026-12-18)
import web_mode     # mode Web (2026-12-08): đọc truyện từ link trang web + khung lướt web /media/px
import lens_mode    # dịch ảnh truyện bằng Google Lens (2026-12-08): /media/lens

# Điện thoại (android/start.sh): KHO_WEB_DIR = bản repo sparse (web + Truyện + Media) ⇒ cổng 9999 phục vụ luôn web (WebHandler)
BASE_DIR = os.environ.get('KHO_WEB_DIR') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # _Tool/6-Đọc truyện TTS/ -> gốc
TOMTAT_DIR = os.path.join(BASE_DIR, "Truyện", "3-Tóm tắt", "2-truyencogiaothao")
RAW_DIR = os.path.join(BASE_DIR, "Truyện", "2-truyencogiaothao")

def remove_accents(input_str):
    if not input_str: return ""
    import unicodedata
    s1 = unicodedata.normalize('NFD', input_str)
    s1 = ''.join([c for c in s1 if unicodedata.category(c) != 'Mn'])
    return s1.replace('đ', 'd').replace('Đ', 'D')

def get_categories():
    categories = {}
    if not os.path.isdir(TOMTAT_DIR): return categories
    for d in os.listdir(TOMTAT_DIR):
        if os.path.isdir(os.path.join(TOMTAT_DIR, d)):
            display_name = re.sub(r'^\d+-', '', d)
            categories[d] = display_name
    return categories

CATEGORIES = get_categories()

def slug_to_title(slug):
    """Chuyển slug file thành tên hiển thị"""
    name = os.path.splitext(slug)[0]
    # Loại bỏ hậu tố chương như -0001, +chuong 0001, -part 1, +123
    name = re.sub(r'[\-\+](chuong|part|chapter|chương)?\s*\d+.*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'-\d+$', '', name)
    name = re.sub(r'\+\d+$', '', name)
    
    name = name.replace('-', ' ').replace('_', ' ').replace('+', ' ')
    name = re.sub(r'\s+', ' ', name).strip()
    return name.title()

def get_all_stories():
    stories = []
    for folder, cat_name in CATEGORIES.items():
        path = os.path.join(TOMTAT_DIR, folder)
        if not os.path.isdir(path):
            continue
        for fname in sorted(os.listdir(path)):
            if not fname.endswith('.txt'):
                continue
            fpath = os.path.join(path, fname)
            size = os.path.getsize(fpath)
            # Kiểm tra có file truyện gốc không
            raw_path = os.path.join(RAW_DIR, folder, fname)
            has_raw = os.path.exists(raw_path)
            stories.append({
                "id": f"{folder}/{fname}",
                "file": fname,
                "folder": folder,
                "category": cat_name,
                "title": slug_to_title(fname),
                "size": size,
                "has_summary": size > 1000,
                "has_raw": has_raw,
            })
    return stories

def read_any_file(uid):
    if not uid: return None
    # Nếu uid đã có base (vd: "Text Mp3/M3/...")
    path = os.path.join(BASE_DIR, uid)
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read(800 * 1024) # 800KB
        except: pass
    return None

def read_story_file(story_id):
    # Trử về summary
    path = os.path.join(TOMTAT_DIR, story_id)
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return f.read()
    return None

def read_raw_file(story_id):
    # Story_id ở đây thường là folder/file.txt
    fpath = os.path.join(RAW_DIR, story_id)
    if not os.path.exists(fpath):
        return None, 0
    with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read(800000)
    total_size = os.path.getsize(fpath)
    return content, total_size

# --- CHECK TRÙNG LIVE (2026-11-30) ---
# Hỏi "bản trùng" cho ĐÚNG truyện đang đọc (khỏi chờ build_trung.py quét xong cả kho ⇒ trung.json).
# Dùng lại chỉ mục check_trung + logic của build_trung ⇒ kết quả live y hệt bản tĩnh.
# Nạp LƯỜI ở lần gọi đầu (~30-60s, tốn ~3.5GB RAM) ⇒ server khởi động vẫn nhẹ như cũ.
import threading
_TRUNG = {}                       # {"ct", "idx", "uid2path", "path2uid"} — nạp 1 lần
_TRUNG_LOAD = threading.Lock()    # chặn nạp chỉ mục 2 lần
_TRUNG_QUERY = threading.Lock()   # mỗi lần chỉ 1 truy vấn (numpy nặng, 1 người dùng ⇒ đủ)

def _trung_ready():
    if _TRUNG:
        return _TRUNG
    with _TRUNG_LOAD:
        if _TRUNG:
            return _TRUNG
        import sys
        sys.path.insert(0, os.path.join(BASE_DIR, "_Tool", "2-Cập nhật web"))
        import build_trung as bt
        with open(os.path.join(BASE_DIR, "stories.json"), encoding="utf-8") as f:
            sj = json.load(f)
        sources = sj["sources"]
        uid2path, path2uid = {}, {}
        for s in sj["stories"]:
            p = bt.uid_to_path(s["uid"], sources)
            if p:
                uid2path[s["uid"]] = p
                path2uid[p] = s["uid"]
        ct, idx = bt.load_index()
        # Live KHÔNG đối xứng hóa được như build_trung (chỉ truy vấn 1 truyện) ⇒ so kỹ NHIỀU ứng viên hơn (6 → 30)
        # để bắt luôn chiều ngược, bù cho việc thiếu đối xứng. Có lru_cache nên chỉ tốn ở truyện/vùng mới.
        ct.RERANK = 30
        _TRUNG.update(ct=ct, idx=idx, uid2path=uid2path, path2uid=path2uid)
    return _TRUNG

def trung_for_uid(uid, nguong=5, top=20):
    T = _trung_ready()
    ct, idx = T["ct"], T["idx"]
    path = T["uid2path"].get(uid)
    if not path:
        return []
    try:
        text = ct.read_text(os.path.join(ct.ROOT_DIR, path))
    except OSError:
        return []
    with _TRUNG_QUERY:
        _, res = idx.query_text(text, exclude=path, top=top + 10)
    out = []
    for r in res:
        u2 = T["path2uid"].get(r["key"])
        if not u2 or u2 == uid:
            continue
        pct = round(100 * max(r["chua"], r["khop"]))   # chép y cao = bản sao; cụm 4 chữ cao = cùng truyện khác bản dịch
        if pct >= nguong:
            out.append([u2, pct])
    return out[:top]

# --- HỖ TRỢ ĐA LUỒNG (THREADING) ---
TTS_SESSION = requests.Session()  # giữ kết nối tới Google ⇒ mỗi câu khỏi bắt tay lại
TTS_SESSION.headers['User-Agent'] = 'Mozilla/5.0'
TTS_CACHE = {}  # câu ⇒ mp3 (nhớ tạm, tối đa 300)

class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True

class StoryHandler(SimpleHTTPRequestHandler):
    # HTTP/1.1 giữ kết nối (2026-12-12): HTTP/1.0 mặc định ⇒ MỖI request mở TCP mới, qua Tailscale mỗi lần thêm 1 vòng mạng.
    # Response nào không có Content-Length (stream proxy, lỗi 500...) ⇒ end_headers tự thêm "Connection: close" như cũ.
    protocol_version = 'HTTP/1.1'

    def log_message(self, format, *args):
        pass  # tắt log

    def send_response(self, code, message=None):
        self._st, self._len_ok = code, False
        super().send_response(code, message)

    def send_header(self, keyword, value):
        k = keyword.lower()
        if k == 'content-length' or (k == 'transfer-encoding' and 'chunked' in str(value).lower()):
            self._len_ok = True
        super().send_header(keyword, value)

    def end_headers(self):
        st = getattr(self, '_st', 200)
        if not getattr(self, '_len_ok', False) and st not in (204, 304) and st >= 200:
            super().send_header('Connection', 'close')  # ⇒ close_connection = True
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'X-Requested-With, Content-Type, Range')
        self.end_headers()

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', len(body))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, html, status=200):
        body = html.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', len(body))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'X-Requested-With, Content-Type, Range')
        # Trang GitHub Pages (https, công khai) gọi vào 127.0.0.1 ⇒ Chrome hỏi preflight Private Network Access
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.end_headers()

    def do_HEAD(self):
        parsed = urlparse(self.path)
        if lens_mode.handle(self, parsed.path, parse_qs(parsed.query)) or web_mode.handle(self, parsed.path, parse_qs(parsed.query)) or media_proxy.handle(self, parsed.path, parse_qs(parsed.query)):
            return
        return super().do_HEAD()

    def do_POST(self):
        # Lịch sử đọc dùng chung (media_proxy.handle_post: POST /media/hist)
        try:
            p = urlparse(self.path)
            if media_proxy.handle_post(self, p.path, parse_qs(p.query)):
                return
            self.send_json({'error': 'Not found'}, 404)
        except Exception as e:
            print(f"!!! LỖI SERVER (POST): {e}")

    def do_GET(self):
        try:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            
            if path.startswith('/api/'):
                print(f"[*] API Request: {path} - Query: {qs}")

            if lens_mode.handle(self, path, qs) or web_mode.handle(self, path, qs) or media_proxy.handle(self, path, qs):
                return

            # Phục vụ file tĩnh mặc định
            if path == '/' or path == '/index.html':
                fpath = os.path.join(BASE_DIR, 'index.html')
                if os.path.exists(fpath):
                    with open(fpath, 'r', encoding='utf-8') as f:
                        self.send_html(f.read())
                    return
            
            if path == '/reader.html':
                fpath = os.path.join(BASE_DIR, 'reader.html')
                if os.path.exists(fpath):
                    with open(fpath, 'r', encoding='utf-8') as f:
                        self.send_html(f.read())
                    return

            # TTS PROXY (2026-11-26): gọi thẳng Google translate_tts 1 LẦN cho cả câu (như web trên điện thoại).
            # Trước dùng gTTS: cắt câu thành khúc ~100 ký tự, gọi Google LẦN LƯỢT từng khúc rồi ghép ⇒ câu dài mất 1,5-5s,
            # file to 40-140 KB. Giờ ~0,3s, file ~10-30 KB, có Content-Length (trình phát chạy mượt), nhớ tạm 300 câu gần nhất.
            elif path == '/tts':
                text = qs.get('q', [''])[0]
                if not text:
                    self.send_response(400); self.end_headers(); return
                try:
                    audio_data = TTS_CACHE.get(text)
                    if audio_data is None:
                        url = 'https://translate.googleapis.com/translate_tts?client=gtx&ie=UTF-8&tl=vi&q=' + quote(text)
                        r = TTS_SESSION.get(url, timeout=15)
                        r.raise_for_status()
                        audio_data = r.content
                        TTS_CACHE[text] = audio_data
                        if len(TTS_CACHE) > 300: TTS_CACHE.pop(next(iter(TTS_CACHE)))
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/mpeg')
                    self.send_header('Content-Length', len(audio_data))
                    self.send_header('Accept-Ranges', 'none')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    try:
                        self.wfile.write(audio_data)
                    except Exception:
                        pass
                except Exception as e:
                    print(f"    -> Lỗi lấy giọng đọc: {e}")
                    try: self.send_response(502); self.end_headers()
                    except: pass
                return

            # Check trùng LIVE: /trung?uid=nguồn/phần ⇒ [[uid_trùng, %], ...] (sắp % giảm) — khớp hệt trung.json
            if path == '/trung':
                uid = unquote(qs.get('uid', [''])[0])
                if not uid:
                    self.send_json([]); return
                try:
                    self.send_json(trung_for_uid(uid))
                except (ImportError, OSError):
                    # Máy không có bộ check trùng (điện thoại: không có _Tool/2-Cập nhật web/build_trung.py + chỉ mục) ⇒
                    # null = "không tính được" ⇒ web dùng trung.json tính sẵn (trước đây trả 500, 2026-12-10)
                    self.send_json(None)
                except Exception as e:
                    print(f"    -> Lỗi check trùng: {e}")
                    self.send_json([], 500)
                return

            # Các API khác
            if path == '/api/stories':
                self.send_json(get_all_stories()); return
            
            if path == '/api/search':
                query = qs.get('q', [''])[0].strip()
                if not query:
                    self.send_json([]); return
                
                print(f"[*] Đang tìm kiếm sâu cho: '{query[:50]}...'")
                import time
                
                # Tiền xử lý query: Bỏ dấu, viết thường, chuẩn hóa khoảng trắng
                q_norm = " ".join(remove_accents(query).lower().split())
                q_words = [w for w in q_norm.split() if len(w) > 1]
                
                # Từ mốc để lọc nhanh (chọn 2 từ dài nhất)
                anchors = sorted(q_words, key=len, reverse=True)[:2] if q_words else []
                
                start_time = time.time()
                results = []
                
                stories_path = os.path.join(BASE_DIR, "stories.json")
                if os.path.exists(stories_path):
                    with open(stories_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    # stories.json gọn: {sources: {nguồn: [thư mục truyện, thư mục tóm tắt]}, stories: [...]}
                    # ⇒ uid "nguồn/đường dẫn" đổi sang đường dẫn file thật trong Truyện/
                    if isinstance(data, dict):
                        srcs = data.get('sources', {})
                        all_stories = data['stories']
                        for s in all_stories:
                            src, _, rest = s['uid'].partition('/')
                            if src in srcs: s['uid'] = srcs[src][0] + '/' + rest
                    else:
                        all_stories = data
                else:
                    all_stories = get_all_stories()

                print(f"    -> Đã nạp {len(all_stories)} truyện. Bắt đầu quét chính xác...")

                for i, s in enumerate(all_stories):
                    if i % 1000 == 0 and i > 0:
                        print(f"    -> Đã quét {i}/{len(all_stories)} truyện...")
                        
                    title = s.get('title','')
                    # 1. Tìm trong tiêu đề (Vẫn giữ logic cũ vì tiêu đề ngắn)
                    if q_norm in remove_accents(title).lower():
                        s['match_type'] = 'title'
                        results.append(s)
                        if len(results) >= 50: break
                        continue
                    
                    # 2. Tìm trong nội dung
                    uid = s.get('uid')
                    if not uid: continue
                    
                    content = read_any_file(uid)
                    if not content: continue
                    
                    # Chỉ lấy 300KB đầu để tìm kiếm cho nhanh
                    content_sample = content[:300000].lower()
                    
                    # LỌC NHANH: Nếu các từ mốc không xuất hiện (cả có dấu/không dấu) thì bỏ qua luôn
                    quick_fail = False
                    for anchor in anchors:
                        if anchor not in content_sample and anchor not in remove_accents(content_sample):
                            quick_fail = True
                            break
                    if quick_fail: continue
                    
                    # KIỂM TRA CHÍNH XÁC CỤM TỪ (Phrase Match)
                    # Chuẩn hóa nội dung truyện
                    content_norm = " ".join(remove_accents(content_sample).split())
                    
                    if q_norm in content_norm:
                        print(f"    [+] Tìm thấy: {title}")
                        s['match_type'] = 'content'
                        results.append(s)
                        if len(results) >= 50: break
                    elif len(q_words) <= 3:
                        # Nếu query ngắn (<= 3 từ), thử kiểm tra xem tất cả các từ có xuất hiện không
                        if all(w in content_norm for w in q_words):
                            s['match_type'] = 'content_loose'
                            results.append(s)
                            if len(results) >= 50: break
                
                print(f"[*] Hoàn tất trong {time.time() - start_time:.2f}s. Kết quả: {len(results)}")
                self.send_json(results); return

            if path == '/api/story':
                sid = unquote(qs.get('id', [''])[0])
                content = read_story_file(sid)
                if content: self.send_json({'id': sid, 'content': content})
                else: self.send_json({'error': 'Not found'}, 404)
                return

            # Nếu không khớp cái nào thì dùng trình phục vụ file mặc định
            return super().do_GET()

        except Exception as e:
            print(f"!!! LỖI SERVER: {e}")
            self.close_connection = True  # có thể đã gửi dở 1 response ⇒ không dùng lại kết nối này
            try: self.send_response(500); self.end_headers()
            except Exception: pass

        else:
            self.send_json({'error': 'Not found'}, 404)

# --- CỔNG CÔNG KHAI cho Cloudflare Tunnel (2026-12-07) ---
# Điện thoại mở web GitHub Pages ⇒ gọi server này qua link https://xxx.trycloudflare.com (tunnel.py) ⇒ cổng 9998.
# Cổng này CHỈ nghe 127.0.0.1 (chỉ cloudflared trên máy vào được), CHỈ cho /media/* + /m, và BẮT BUỘC có ?k=<mã khoá>
# (tunnel_secret.json, không đẩy lên GitHub) ⇒ người lạ có link cũng không xem được danh mục / dùng ké proxy / đọc file máy.
PUBLIC_PORT = 9998
SECRET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tunnel_secret.json')


def load_public_key():
    try:
        with open(SECRET_FILE, encoding='utf-8') as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    if not cfg.get('key'):
        cfg['key'] = secrets.token_urlsafe(18)
        with open(SECRET_FILE, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
    return cfg['key']


class PublicHandler(StoryHandler):
    public = True   # media_proxy: link con trong m3u8 mang theo mã khoá
    key = ''

    def _allowed(self):
        p = urlparse(self.path)
        qs = parse_qs(p.query)
        if not (p.path == '/m' or p.path.startswith('/media/')):
            return None
        # Khung lướt web (iframe chạy script trang lạ) dùng mã riêng t, không cầm mã khoá chính
        if p.path in ('/media/px', '/media/pxa', '/media/frame', '/media/fx'):
            ok = hmac.compare_digest(qs.get('t', [''])[0].encode(), web_mode.px_token().encode())
            return (p.path, qs) if ok else None
        if not hmac.compare_digest(qs.get('k', [''])[0].encode(), self.key.encode()):
            return None
        return p.path, qs

    def _deny(self):
        self.send_response(403)
        self.send_header('Content-Length', '0')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()

    def do_GET(self):
        a = self._allowed()
        if not a:
            return self._deny()
        try:
            lens_mode.handle(self, *a) or web_mode.handle(self, *a) or media_proxy.handle(self, *a)
        except Exception as e:
            print(f"!!! LỖI SERVER (tunnel): {e}")

    def do_HEAD(self):
        a = self._allowed()
        if not a:
            return self._deny()
        lens_mode.handle(self, *a) or web_mode.handle(self, *a) or media_proxy.handle(self, *a)

    def do_POST(self):
        a = self._allowed()
        if not a:
            return self._deny()
        try:
            if not media_proxy.handle_post(self, *a):
                self.send_json({'error': 'Not found'}, 404)
        except Exception as e:
            print(f"!!! LỖI SERVER (tunnel POST): {e}")


# --- WEB TRÊN ĐIỆN THOẠI QUA TAILSCALE (2026-12-09) ---
# Máy khác (iPhone / PC cùng tài khoản Tailscale) mở thẳng http://<IP Tailscale điện thoại>:9999 ⇒ web + Video/Ảnh + lịch sử
# cùng 1 server, không cần GitHub Pages / Cloudflare Tunnel. Không mã khoá: chỉ nghe IP Tailscale (+ 127.0.0.1) ⇒ chỉ máy
# trong tailnet vào được, máy lạ cùng wifi thì không. http (không phải https) ⇒ không có service worker ⇒ file web gửi
# `no-cache` (đổi code là thấy ngay, không đổi ⇒ 304) — giống web_server.py của bat 3.
class WebHandler(StoryHandler):
    # Python đoán kiểu file theo máy (Windows: registry ⇒ .js thành text/plain) ⇒ ghi cứng
    extensions_map = {**StoryHandler.extensions_map, '.js': 'text/javascript', '.css': 'text/css',
                      '.json': 'application/json', '.html': 'text/html', '.svg': 'image/svg+xml', '.gz': 'application/gzip'}

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=BASE_DIR, **kw)

    def end_headers(self):
        p = urlparse(self.path).path
        if not getattr(self, '_cc', False) and \
                not (p == '/m' or p.startswith(('/media/', '/api/', '/tts', '/trung'))):  # API tự đặt Cache-Control riêng
            self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def do_GET(self):
        self._cc = False
        try:
            if self._static():
                return
        except OSError:
            pass
        super().do_GET()

    def _static(self):
        """File web dạng chữ (js/css/json/html…) ⇒ gzip + ETag; js/css có ?v= ⇒ cache 1 năm (index.html tự đóng dấu ?v=)."""
        u = urlparse(self.path)
        p = unquote(u.path)
        if p == '/':
            p = '/index.html'
        if p.startswith(('/media/', '/api/')) or p in ('/m', '/tts', '/trung'):
            return False
        ext = os.path.splitext(p)[1].lower()
        if ext not in _GZ_EXT:
            return False
        fp = self.translate_path(p)
        if not os.path.isfile(fp):
            return False
        if ext == '.html':
            raw = _stamp_assets(_read(fp))
            etag = '"' + hashlib.md5(raw).hexdigest()[:20] + '"'
            gz = None
        else:
            raw, etag, gz = None, *_static_entry(fp)
        immutable = ext != '.html' and re.search(r'(^|&)v=', u.query)
        cc = 'public, max-age=31536000, immutable' if immutable else 'no-cache'
        self._cc = True
        inm = self.headers.get('If-None-Match') or ''
        if etag in inm:
            self.send_response(304)
            self.send_header('ETag', etag)
            self.send_header('Cache-Control', cc)
            self.end_headers()
            return True
        use_gz = 'gzip' in (self.headers.get('Accept-Encoding') or '')
        if use_gz and gz is None and raw is not None and len(raw) > 1024:
            gz = gzip.compress(raw, 6)
        if use_gz and gz is not None:
            body = gz
        else:
            body = raw if raw is not None else _read(fp)
        ctype = self.extensions_map.get(ext) or self.guess_type(fp)
        self.send_response(200)
        self.send_header('Content-Type', ctype + ('; charset=utf-8' if 'charset' not in ctype else ''))
        self.send_header('Content-Length', str(len(body)))
        if body is gz:
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Vary', 'Accept-Encoding')
        self.send_header('ETag', etag)
        self.send_header('Cache-Control', cc)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)
        return True


# ---- file web tĩnh: gzip sẵn + phiên bản tự động (2026-12-12) ----
# Web mở qua http://<IP Tailscale> ⇒ không có service worker ⇒ trước đây mỗi lần mở trang hỏi lại ~15 file (no-cache) +
# gửi thô (stories.json 5 MB). Giờ: nén gzip (stories.json còn ~1 MB), và index.html được đóng dấu ?v=<giờ sửa file> cho
# từng js/css ⇒ trình duyệt giữ 1 năm, sửa file là dấu đổi ⇒ tải bản mới, khỏi nhớ tăng ?v= bằng tay.
_GZ_EXT = {'.js', '.css', '.json', '.html', '.svg', '.txt', '.map', '.webmanifest'}
_static_cache, _static_lk = {}, threading.Lock()
_ASSET_RE = re.compile(r'((?:src|href)=")((?!https?:|//|data:|#)[^"?#]+\.(?:js|css))(?:\?[^"#]*)?"')


def _read(fp):
    with open(fp, 'rb') as f:
        return f.read()


def _static_entry(fp):
    """(etag, gzip) của file — nén 1 lần, nén lại khi file đổi (mtime / size)."""
    st = os.stat(fp)
    key = (st.st_mtime_ns, st.st_size)
    hit = _static_cache.get(fp)
    if hit and hit[0] == key:
        return hit[1], hit[2]
    with _static_lk:
        hit = _static_cache.get(fp)
        if hit and hit[0] == key:
            return hit[1], hit[2]
        raw = _read(fp)
        gz = gzip.compress(raw, 6) if len(raw) > 1024 else None
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        _static_cache[fp] = (key, etag, gz)
        return etag, gz


def _stamp_assets(html):
    """src="x.js?v=5" ⇒ src="x.js?v=<giờ sửa + cỡ file>" (file có thật trong BASE_DIR)."""
    def rep(m):
        fp = os.path.join(BASE_DIR, m.group(2).lstrip('/'))
        try:
            st = os.stat(fp)
        except OSError:
            return m.group(0)
        return f'{m.group(1)}{m.group(2)}?v={int(st.st_mtime):x}{st.st_size:x}"'
    return _ASSET_RE.sub(rep, html.decode('utf-8')).encode('utf-8')


def _ts_watch(port, handler, first_ip):
    """Giữ cổng Tailscale sống (lỗi thật 2026-12-14): app Tailscale kết nối lại (đổi wifi, máy ngủ, mạng chập chờn lúc
    quét link lâu...) ⇒ Android gỡ IP 100.x khỏi card VPN và HUỶ luôn socket đang nghe trên IP đó ⇒ máy khác bị
    "Connection refused" dù server vẫn chạy (127.0.0.1 vẫn sống) ⇒ trước đây phải Ctrl+C bật lại kho.
    Giờ cứ 15s tự gọi thử IP Tailscale:9999, không vào được ⇒ đóng socket cũ, mở lại trên IP hiện tại.
    Tailscale chưa bật lúc chạy server ⇒ bật lên sau cũng tự mở.
    Mất IP Tailscale quá 30s ⇒ gọi app Tailscale nối lại, mỗi phút 1 lần (lỗi thật 2026-12-23: A10 cạn RAM lúc quét 3h ⇒ Android
    tắt app Tailscale ⇒ web mất tới 9h sáng; "Luôn bật VPN" của Android có lần kéo app dậy, có lần không)."""
    import shutil
    import socket
    import subprocess
    from tunnel import tailscale_ip
    srv, ip = None, ''
    am, lost = shutil.which('am'), 0   # am chỉ có trên Termux ⇒ PC bỏ qua

    def bind(new_ip):
        nonlocal srv, ip
        if srv:
            srv._BaseServer__shutdown_request = True  # luồng serve_forever cũ tự thoát ở vòng poll sau
            srv.server_close()
            srv = None
        srv = ThreadedHTTPServer((new_ip, port), handler)
        ip = new_ip
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    if first_ip:
        try:
            bind(first_ip)
        except OSError as e:
            print(f'[tailscale] chưa mở được cổng {first_ip}:{port}: {e}')
    while True:
        time.sleep(15)
        try:
            cur = tailscale_ip()
            if not cur:  # Tailscale đang tắt / đang kết nối lại ⇒ chờ, lâu quá thì gọi dậy
                lost += 1
                if am and lost % 4 == 2:
                    print(f"[tailscale] {time.strftime('%H:%M:%S')} mất kết nối ⇒ gọi app Tailscale nối lại", flush=True)
                    subprocess.run([am, 'broadcast', '-a', 'com.tailscale.ipn.CONNECT_VPN', '-n', 'com.tailscale.ipn/.IPNReceiver'],
                                   stdout=subprocess.DEVNULL, timeout=30)
                continue
            lost = 0
            if srv and cur == ip:
                try:
                    socket.create_connection((ip, port), timeout=5).close()
                    continue  # còn sống
                except OSError:
                    pass
            bind(cur)
            print(f"[tailscale] {time.strftime('%H:%M:%S')} mở lại cổng web: http://{cur}:{port}", flush=True)
        except Exception as e:
            print('[tailscale] canh cổng lỗi:', e, flush=True)


if __name__ == '__main__':
    port = 9999
    handler = WebHandler if os.environ.get('KHO_WEB_DIR') else StoryHandler
    server = ThreadedHTTPServer((os.environ.get('KHO_BIND', '0.0.0.0'), port), handler)  # Android: 127.0.0.1
    PublicHandler.key = load_public_key()
    web_mode.PX_KEY = PublicHandler.key
    web_mode.start()
    media_proxy.start_sched()  # hẹn giờ quét mục mới Video / Hình ảnh mỗi ngày (nguồn đã tích trên web)
    kho_update.start_loop()    # điện thoại: tự kiểm GitHub 30 phút / lần, có bản mới ⇒ tự tải code / web / truyện
    import kho_truyen
    kho_truyen.start_loop()    # điện thoại: tự tải truyện mới mỗi ngày lúc 5h (truyencogiaothao, fsnovel)
    pub = ThreadedHTTPServer(('127.0.0.1', PUBLIC_PORT), PublicHandler)
    threading.Thread(target=pub.serve_forever, daemon=True).start()
    ts = ''
    if os.environ.get('KHO_TAILSCALE'):
        from tunnel import tailscale_ip
        ts = tailscale_ip()
        threading.Thread(target=_ts_watch, args=(port, handler, ts), daemon=True).start()
    print("========================================")
    print(f"🌟 TTS PROXY - ĐA LUỒNG SIÊU ỔN ĐỊNH")
    print(f"🌟 Đang chạy tại: http://localhost:{port}")
    print(f"🌟 Cổng cho tunnel (điện thoại): 127.0.0.1:{PUBLIC_PORT}")
    if os.environ.get('KHO_TAILSCALE'):
        print(f"🌟 Tailscale: http://{ts}:{port}" if ts else "[!] Chưa thấy Tailscale (app Tailscale chưa bật?) ⇒ chưa mở web cho máy khác")
    print("========================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer đã dừng.")
