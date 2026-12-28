# -*- coding: utf-8 -*-
"""
Mở mode Video + Hình ảnh cho ĐIỆN THOẠI (web GitHub Pages) qua Cloudflare Tunnel — 2026-12-07.

    Điện thoại ──> web GitHub Pages ──> https://xxx.trycloudflare.com ──(tunnel)──> máy này: story_server.py cổng 9998

1. Bật story_server.py (cửa sổ "TTS proxy") nếu chưa chạy.
2. Tải cloudflared.exe về cạnh file này nếu máy chưa có (1 lần, ~60 MB, chính chủ Cloudflare trên GitHub).
3. Chạy tunnel nhanh (miễn phí, không cần tài khoản) ⇒ được link https://xxx.trycloudflare.com (mỗi lần chạy 1 link mới).
4. Ghi {link, mã khoá} vào file kho-truyen-server.json trong CHÍNH Gist lịch sử của web ⇒ web (mã Gist ghi sẵn trong
   history.js, đọc không cần token — 2026-12-09) tự biết link mới, không phải gõ gì. Tắt tunnel (Ctrl+C) ⇒ xoá link trong Gist.

Máy này dùng token GitHub quyền gist (server còn dùng token này để ghi lịch sử đọc lên Gist):
lấy từ `gh auth token` (GitHub CLI đã đăng nhập) hoặc hỏi 1 lần rồi lưu vào tunnel_secret.json (KHÔNG đẩy lên GitHub).
"""
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SECRET_FILE = os.path.join(HERE, 'tunnel_secret.json')
EXE = os.path.join(HERE, 'cloudflared.exe')
EXE_URL = 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe'
LOCAL_PORT, PUBLIC_PORT = 9999, 9998
WIN = os.name == 'nt'   # Windows (máy tính) hoặc Android Termux (điện thoại làm server: android/start.sh)
HIST_FILE = 'kho-truyen-history.json'      # file lịch sử web đang đồng bộ (history.js)
SERVER_FILE = 'kho-truyen-server.json'     # file link tunnel (history.js đọc khi đồng bộ)


def say(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- tunnel_secret.json: {key, token, gist_id}
def load_cfg():
    try:
        with open(SECRET_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cfg(cfg):
    with open(SECRET_FILE, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- GitHub Gist
def gh(token, path, method='GET', body=None):
    req = urllib.request.Request('https://api.github.com' + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                          'User-Agent': 'kho-truyen-tunnel', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b'null')


def token_ok(token):
    try:
        gh(token, '/gists?per_page=1')
        return True
    except Exception:
        return False


def get_token(cfg):
    t = os.environ.get('KHO_GH_TOKEN')  # truyền tạm lúc chạy, không lưu
    if t and token_ok(t):
        return t
    if cfg.get('token') and token_ok(cfg['token']):
        return cfg['token']
    try:  # GitHub CLI đã đăng nhập (đăng nhập mặc định có quyền gist)
        t = subprocess.run(['gh', 'auth', 'token'], capture_output=True, text=True, timeout=15).stdout.strip()
        if t and token_ok(t):
            return t
    except Exception:
        pass
    say('\nCần token GitHub có quyền "gist" (cùng tài khoản đang giữ Gist lịch sử).')
    say('Tạo tại: https://github.com/settings/tokens/new?scopes=gist&description=Kho+Truyen+tunnel')
    while True:
        t = input('Dán token rồi Enter: ').strip()
        if t and token_ok(t):
            cfg['token'] = t
            save_cfg(cfg)
            return t
        say('Token sai hoặc không có quyền gist, thử lại.')


def find_gist(token):
    for page in range(1, 6):
        lst = gh(token, f'/gists?per_page=100&page={page}')
        for g in lst:
            if HIST_FILE in (g.get('files') or {}):
                return g['id']
        if len(lst) < 100:
            break
    return None


def publish(cfg, url):
    body = {'files': {SERVER_FILE: {'content': json.dumps({'url': url, 'key': cfg['key'] if url else '',
                                                           't': int(time.time() * 1000)})}}}
    for i in range(3):
        try:
            gh(cfg['token'], '/gists/' + cfg['gist_id'], 'PATCH', body)
            return True
        except Exception as e:
            say(f'  [!] Ghi Gist lỗi ({e}), thử lại...')
            time.sleep(3)
    return False


def gist_url(cfg):
    """Link tunnel đang ghi trong Gist ('' nếu trống, None nếu không đọc được)."""
    try:
        f = (gh(cfg['token'], '/gists/' + cfg['gist_id']).get('files') or {}).get(SERVER_FILE)
        return json.loads(f['content']).get('url') or '' if f else ''
    except Exception:
        return None


# ---------------------------------------------------------------- server + cloudflared
def tailscale_ip():
    """IP Tailscale (100.x) của máy này, '' nếu Tailscale chưa bật. Không gửi gói nào: chỉ hỏi máy sẽ đi đường nào tới
    100.100.100.100 (DNS của Tailscale) ⇒ không cần quyền đọc card mạng (Termux)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('100.100.100.100', 53))
        ip = s.getsockname()[0]
        return ip if ip.startswith('100.') else ''
    except OSError:
        return ''
    finally:
        s.close()


def ping(port, key=''):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/media/ping' + (f'?k={key}' if key else ''), timeout=3) as r:
            return json.loads(r.read()).get('ok')
    except Exception:
        return False


def ensure_server(key):
    if ping(PUBLIC_PORT, key):
        return True
    if ping(LOCAL_PORT):
        say('\n[!] Cửa sổ "TTS proxy" đang chạy bản CŨ (chưa có cổng cho tunnel).')
        say('    Đóng cửa sổ "TTS proxy" đó rồi chạy lại file này.')
        return False
    say('Bật server (cửa sổ "TTS proxy")...')
    if WIN:
        p = subprocess.Popen([sys.executable, os.path.join(HERE, 'story_server.py')], cwd=HERE,
                             creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))
    else:  # Termux: không có cửa sổ riêng ⇒ chạy nền, ghi log ra server.log
        log = open(os.path.join(HERE, 'server.log'), 'a', encoding='utf-8')
        p = subprocess.Popen([sys.executable, os.path.join(HERE, 'story_server.py')], cwd=HERE, stdout=log, stderr=log,
                             start_new_session=True)
    for _ in range(180):  # A10 cạn RAM: lên chậm hơn 30s ⇒ trước đây bỏ cuộc rồi start.sh tắt luôn server đang nạp (2026-12-28)
        time.sleep(1)
        if ping(PUBLIC_PORT, key):
            return True
        if p.poll() is not None:
            break
    say('[!] Server không lên được — xem lỗi trong ' + ('cửa sổ "TTS proxy".' if WIN else 'server.log'))
    return False


def cloudflared_path():
    if os.path.exists(EXE):
        return EXE
    p = shutil.which('cloudflared')
    if p:
        return p
    if not WIN:
        raise SystemExit('[!] Chưa có cloudflared — chạy: pkg install cloudflared')
    say('Tải cloudflared (1 lần, ~60 MB)...')
    tmp = EXE + '.part'
    urllib.request.urlretrieve(EXE_URL, tmp)
    os.replace(tmp, EXE)
    return EXE


def run_tunnel(exe, cfg, stop):
    """Chạy cloudflared tới khi nó dừng. Thấy link ⇒ chờ link vào được ⇒ ghi Gist."""
    p = subprocess.Popen([exe, 'tunnel', '--no-autoupdate', '--url', f'http://127.0.0.1:{PUBLIC_PORT}'],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    stop['proc'] = p
    url = None
    for line in p.stdout:
        if url:
            continue  # đọc cho hết để cloudflared không bị nghẽn
        m = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', line)
        if not m:
            continue
        url = m.group(0)
        stop['url'] = url
        say(f'\nLink tunnel: {url}')
        threading.Thread(target=announce, args=(cfg, url), daemon=True).start()
    p.wait()
    return url


def announce(cfg, url):
    # Link mới cần vài chục giây DNS mới nhận (hỏi sớm quá ⇒ Windows / điện thoại nhớ "không có" mấy phút)
    # ⇒ chờ 10s rồi thử tới khi vào được mới báo điện thoại (tối đa ~4 phút).
    say('Chờ link hoạt động...')
    time.sleep(10)
    for _ in range(60):
        try:
            with urllib.request.urlopen(f'{url}/media/ping?k={cfg["key"]}', timeout=8) as r:
                if json.loads(r.read()).get('ok'):
                    break
        except Exception:
            if WIN:
                subprocess.run(['ipconfig', '/flushdns'], capture_output=True)  # bỏ kết quả "không có" Windows vừa nhớ
            time.sleep(4)
    else:
        say('  [!] Chưa vào được link sau ~4 phút — vẫn ghi vào Gist, điện thoại thử lại sau.')
    if publish(cfg, url):
        say('Đã ghi link vào Gist. Mở web Kho Truyện trên máy bất kỳ — nút Video / Hình ảnh + lịch sử chung tự có.')
        say('Muốn tắt: bấm Ctrl+C trong cửa sổ này (đóng thẳng cửa sổ thì điện thoại vẫn giữ link cũ, chỉ là không vào được).')


def main():
    say('=' * 60)
    say('  KHO TRUYỆN — SERVER QUA TAILSCALE' if '--no-tunnel' in sys.argv else '  MỞ VIDEO / HÌNH ẢNH CHO ĐIỆN THOẠI (Cloudflare Tunnel)')
    say('=' * 60)
    cfg = load_cfg()
    if not cfg.get('key'):
        cfg['key'] = secrets.token_urlsafe(18)
        save_cfg(cfg)
    cfg['token'] = get_token(cfg)
    if not cfg.get('gist_id'):
        cfg['gist_id'] = find_gist(cfg['token'])
        if not cfg['gist_id']:
            say('\n[!] Token này không thấy Gist lịch sử (kho-truyen-history.json, mã ghi trong history.js) — dùng token của tài khoản giữ Gist.')
            return 1
        save_cfg(cfg)
    if not ensure_server(cfg['key']):
        return 1
    ts = tailscale_ip() if os.environ.get('KHO_TAILSCALE') else ''
    if ts:
        say(f'\nWeb qua Tailscale: http://{ts}:{LOCAL_PORT}   (máy khác cùng tài khoản Tailscale mở link này)')
    if '--no-tunnel' in sys.argv:  # chỉ Tailscale (android/start.sh: kho ts) ⇒ không cloudflared, không ghi Gist
        if not ts:
            say('[!] Chưa thấy Tailscale — server vẫn chạy, bật app Tailscale là tự vào được (story_server._ts_watch).')
        say('Muốn tắt: Ctrl+C.')
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    exe = cloudflared_path()
    stop = {}
    try:
        while True:
            say('Mở tunnel...')
            run_tunnel(exe, cfg, stop)
            say('[!] Tunnel bị ngắt — mở lại sau 5 giây (link sẽ đổi, điện thoại tự nhận khi đồng bộ).')
            time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        p = stop.get('proc')
        if p and p.poll() is None:
            p.terminate()
        # Có thể đang chạy 2 host (PC + điện thoại) chung 1 Gist ⇒ chỉ xoá khi link trong Gist là của máy này,
        # link của máy kia thì để nguyên (xoá ⇒ web mất nút Video / Hình ảnh dù máy kia vẫn chạy)
        cur = gist_url(cfg)
        if cur and cur != stop.get('url'):
            say('\nĐang tắt — Gist đang giữ link của máy khác, để nguyên.')
        else:
            say('\nĐang tắt — xoá link trong Gist...')
            publish(cfg, '')
    return 0


if __name__ == '__main__':
    sys.exit(main())
